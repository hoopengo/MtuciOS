//! COM1 (0x3F8) — вывод в serial-порт QEMU (`-serial mon:stdio`).
//! Своя минимальная реализация 16550 UART вместо отдельного крейта.

use core::fmt;
use core::fmt::Write;
use spinning_top::Spinlock;
use x86_64::instructions::port::Port;

pub struct SerialPort {
    base: u16,
}

impl SerialPort {
    pub const fn new(base: u16) -> Self {
        SerialPort { base }
    }

    fn port(&self, offset: u16) -> Port<u8> {
        Port::new(self.base + offset)
    }

    /// Инициализация UART: DLAB, делитель 38400 бод, 8n1, FIFO.
    pub unsafe fn init(&mut self) {
        unsafe {
            self.port(1).write(0x00); // отключить прерывания UART
            self.port(3).write(0x80); // DLAB
            self.port(0).write(0x03); // делитель: младший байт
            self.port(1).write(0x00); // делитель: старший байт
            self.port(3).write(0x03); // 8 бит данных, без паритета, 1 стоп
            self.port(2).write(0xC7); // FIFO: включить, очистить, 14 байт
            self.port(4).write(0x0B); // DTR, RTS, OUT2
        }
    }

    fn write_byte(&mut self, byte: u8) {
        // ждём, пока передатчик не опустошится (бит 5 регистра состояния)
        while unsafe { self.port(5).read() } & 0x20 == 0 {
            core::hint::spin_loop();
        }
        unsafe { self.port(0).write(byte) };
    }
}

impl fmt::Write for SerialPort {
    fn write_str(&mut self, s: &str) -> fmt::Result {
        for byte in s.bytes() {
            self.write_byte(byte);
        }
        Ok(())
    }
}

pub static SERIAL: Spinlock<SerialPort> = Spinlock::new(SerialPort::new(0x3F8));

pub fn init() {
    unsafe { SERIAL.lock().init() };
}

pub fn print(args: fmt::Arguments) {
    use x86_64::instructions::interrupts;
    interrupts::without_interrupts(|| {
        let _ = SERIAL.lock().write_fmt(args);
    });
}

#[macro_export]
macro_rules! serial_print {
    ($($arg:tt)*) => ($crate::serial::print(format_args!($($arg)*)));
}

#[macro_export]
macro_rules! serial_println {
    () => ($crate::serial_print!("\n"));
    ($($arg:tt)*) => ($crate::serial_print!("{}\n", format_args!($($arg)*)));
}
