//! Клавиатура: очередь scancode из IRQ1 + async-задача печати (пост
//! «Hardware Interrupts» и «Async/Await» из os.phil-opp.com).
//!
//! IRQ1 кладёт scancode в очередь и будит задачу через сохранённый
//! Waker. Задача декодирует клавиши (`pc-keyboard`) и печатает
//! Unicode-символы на экран — ровно как `print_keypresses` в блоге.

use core::future::Future;
use core::pin::Pin;
use core::task::{Context, Poll, Waker};
use pc_keyboard::{layouts::Us104Key, DecodedKey, HandleControl, KeyState, Keyboard, ScancodeSet1};
use spinning_top::Spinlock;

// --- очередь scancode (кольцевой буфер, без аллокаций в прерывании) ---

struct ScancodeQueue {
    buffer: [u8; 256],
    head: usize,
    tail: usize,
}

impl ScancodeQueue {
    const fn new() -> Self {
        ScancodeQueue {
            buffer: [0; 256],
            head: 0,
            tail: 0,
        }
    }

    fn push(&mut self, scancode: u8) {
        let next = (self.head + 1) % self.buffer.len();
        if next == self.tail {
            return; // очередь полна — пропускаем символ, ядро не падаем
        }
        self.buffer[self.head] = scancode;
        self.head = next;
    }

    fn pop(&mut self) -> Option<u8> {
        if self.head == self.tail {
            return None;
        }
        let byte = self.buffer[self.tail];
        self.tail = (self.tail + 1) % self.buffer.len();
        Some(byte)
    }
}

static QUEUE: Spinlock<ScancodeQueue> = Spinlock::new(ScancodeQueue::new());
static WAKER: Spinlock<Option<Waker>> = Spinlock::new(None);

pub fn push_scancode(scancode: u8) {
    QUEUE.lock().push(scancode);
}

pub fn wake() {
    if let Some(waker) = WAKER.lock().take() {
        waker.wake();
    }
}

/// Future одного scancode: Ready, если в очереди есть байт,
/// иначе сохраняет Waker и возвращает Pending.
struct ScancodeReader;

impl Future for ScancodeReader {
    type Output = u8;

    fn poll(self: Pin<&mut Self>, cx: &mut Context) -> Poll<u8> {
        if let Some(byte) = QUEUE.lock().pop() {
            Poll::Ready(byte)
        } else {
            *WAKER.lock() = Some(cx.waker().clone());
            Poll::Pending
        }
    }
}

/// Задача из поста «Async/Await»: ждёт scancode, декодирует и печатает символ.
pub async fn print_keypresses() {
    let mut keyboard = Keyboard::new(ScancodeSet1::new(), Us104Key, HandleControl::Ignore);
    loop {
        let scancode = ScancodeReader.await;
        let event = match keyboard.add_byte(scancode) {
            Ok(Some(event)) => event,
            _ => continue,
        };
        if event.state != KeyState::Down {
            continue;
        }
        if let Some(DecodedKey::Unicode(character)) = keyboard.process_keyevent(event) {
            print!("{}", character);
        }
    }
}
