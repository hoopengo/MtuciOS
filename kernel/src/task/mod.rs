//! Кооперативная многозадачность на async/await (пост «Async/Await»).
//! Минимальный SimpleExecutor из поста phil-opp: одна задача,
//! переопрос только после `wake()`, между опросами — `hlt`.

pub mod keyboard;

use alloc::boxed::Box;
use alloc::sync::Arc;
use alloc::task::Wake;
use core::future::Future;
use core::pin::Pin;
use core::sync::atomic::{AtomicBool, Ordering};
use core::task::{Context, Poll, Waker};

struct WakeData {
    awoken: AtomicBool,
}

impl Wake for WakeData {
    fn wake(self: Arc<Self>) {
        self.awoken.store(true, Ordering::SeqCst);
    }
}

pub struct Task {
    awoken: Arc<WakeData>,
    waker: Waker,
    future: Pin<Box<dyn Future<Output = ()> + Send>>,
}

impl Task {
    pub fn new(future: impl Future<Output = ()> + Send + 'static) -> Task {
        let awoken = Arc::new(WakeData {
            awoken: AtomicBool::new(true),
        });
        let waker = Waker::from(awoken.clone());
        Task {
            awoken,
            waker,
            future: Box::pin(future),
        }
    }
}

pub struct SimpleExecutor {
    task: Option<Task>,
}

impl SimpleExecutor {
    pub const fn new() -> Self {
        SimpleExecutor { task: None }
    }

    pub fn spawn(&mut self, task: Task) {
        self.task = Some(task);
    }

    pub fn run(&mut self) -> ! {
        while let Some(task) = self.task.as_mut() {
            if task.awoken.awoken.swap(false, Ordering::SeqCst) {
                let mut context = Context::from_waker(&task.waker);
                match task.future.as_mut().poll(&mut context) {
                    Poll::Ready(()) => {
                        self.task = None;
                        break;
                    }
                    Poll::Pending => {}
                }
            } else {
                // нечего делать, пока прерывание не разбудит задачу
                x86_64::instructions::hlt();
            }
        }
        loop {
            x86_64::instructions::hlt();
        }
    }
}
