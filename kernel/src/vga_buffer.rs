//! VGA text mode (пост «VGA Text Mode»): вывод текста в видеопамять 0xb8000, 80x25.
//! Небезопасный доступ к железу инкапсулирован в `Writer`,
//! снаружи — безопасный `println!` как в обычном Rust.

use core::fmt;
use core::fmt::Write;
use spinning_top::Spinlock;
use x86_64::instructions::interrupts;

const BUFFER_HEIGHT: usize = 25;
const BUFFER_WIDTH: usize = 80;
const VGA_BUFFER_ADDR: usize = 0xb8000;

#[allow(dead_code)]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
pub enum Color {
    Black = 0,
    Blue = 1,
    Green = 2,
    Cyan = 3,
    Red = 4,
    Magenta = 5,
    Brown = 6,
    LightGray = 7,
    DarkGray = 8,
    LightBlue = 9,
    LightGreen = 10,
    LightCyan = 11,
    LightRed = 12,
    Pink = 13,
    Yellow = 14,
    White = 15,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(C)]
struct BufferChar {
    ascii_character: u8,
    color_code: u8,
}

#[repr(transparent)]
struct Buffer {
    chars: [[BufferChar; BUFFER_WIDTH]; BUFFER_HEIGHT],
}

pub struct Writer {
    column_position: usize,
    row_position: usize,
    color_code: u8,
    buffer: *mut Buffer,
}

// доступ к одному статическому буферу защищён Spinlock — Writer можно слать между задачами
unsafe impl Send for Writer {}
unsafe impl Sync for Writer {}

impl Writer {
    pub const fn new() -> Writer {
        Writer {
            column_position: 0,
            row_position: BUFFER_HEIGHT - 1,
            color_code: (Color::Black as u8) << 4 | Color::Yellow as u8,
            buffer: VGA_BUFFER_ADDR as *mut Buffer,
        }
    }

    #[allow(dead_code)] // API для смены цвета, в демо не используется
    pub fn set_color(&mut self, fg: Color, bg: Color) {
        self.color_code = (bg as u8) << 4 | (fg as u8);
    }

    pub fn clear(&mut self) {
        self.column_position = 0;
        self.row_position = BUFFER_HEIGHT - 1;
        for row in 0..BUFFER_HEIGHT {
            self.clear_row(row);
        }
    }

    fn clear_row(&mut self, row: usize) {
        let blank = BufferChar {
            ascii_character: b' ',
            color_code: self.color_code,
        };
        for col in 0..BUFFER_WIDTH {
            unsafe { core::ptr::write_volatile(self.buffer_addr(row, col), blank) };
        }
    }

    fn buffer_addr(&self, row: usize, col: usize) -> *mut BufferChar {
        unsafe { (*self.buffer).chars[row].as_mut_ptr().add(col) }
    }

    pub fn write_byte(&mut self, byte: u8) {
        match byte {
            b'\n' => self.newline(),
            b'\r' => self.column_position = 0,
            0x08 => {
                // Backspace: шаг назад и стереть символ под курсором
                if self.column_position > 0 {
                    self.column_position -= 1;
                }
            }
            _ => {
                if self.column_position >= BUFFER_WIDTH {
                    self.newline();
                }
                let row = self.row_position;
                let col = self.column_position;
                let color_code = self.color_code;
                unsafe {
                    core::ptr::write_volatile(
                        self.buffer_addr(row, col),
                        BufferChar {
                            ascii_character: byte,
                            color_code,
                        },
                    );
                }
                self.column_position += 1;
            }
        }
    }

    fn newline(&mut self) {
        self.column_position = 0;
        self.row_position += 1;
        if self.row_position >= BUFFER_HEIGHT {
            self.scroll_up();
            self.row_position = BUFFER_HEIGHT - 1;
        }
    }

    fn scroll_up(&mut self) {
        for row in 1..BUFFER_HEIGHT {
            for col in 0..BUFFER_WIDTH {
                let character = unsafe { core::ptr::read_volatile(self.buffer_addr(row, col)) };
                unsafe { core::ptr::write_volatile(self.buffer_addr(row - 1, col), character) };
            }
        }
        self.clear_row(BUFFER_HEIGHT - 1);
    }

    pub fn write_string(&mut self, s: &str) {
        for byte in s.bytes() {
            match byte {
                // printable ASCII + \n, \r, backspace
                0x20..=0x7e | b'\n' | b'\r' | 0x08 => self.write_byte(byte),
                _ => self.write_byte(b'?'),
            }
        }
    }
}

impl fmt::Write for Writer {
    fn write_str(&mut self, s: &str) -> fmt::Result {
        self.write_string(s);
        Ok(())
    }
}

/// Переключить VGA из VBE-графики (1280x720, оставлена bootloader 0.11)
/// обратно в текстовый режим 3 (80x25): регистры по таблице SeaBIOS VGABIOS
/// (stdvgamodes.c, mode 0x03). Шрифт в плоскости 2 при этом уже загружен
/// SeaBIOS при начальной установке текстового режима — VBE его не трогает.
pub fn set_text_mode_3(physical_memory_offset: u64) {
    use x86_64::instructions::port::Port;
    unsafe {
        // Отключить Bochs DISPI (VBE linear framebuffer): пока он активен,
        // QEMU показывает LFB и игнорирует регистры VGA text mode.
        Port::<u16>::new(0x01CE).write(4); // VBE_DISPI_INDEX_ENABLE
        Port::<u16>::new(0x01CF).write(0);
        let out = |port: u16, val: u8| Port::<u8>::new(port).write(val);
        let inp = |port: u16| Port::<u8>::new(port).read();

        // DAC: палитра pal_ega[0..16], повторённая для DAC[16..64]
        // (attribute-регистры указывают туда значениями 0x38..0x3f)
        const PAL16: [u8; 48] = [
            0x00, 0x00, 0x00, 0x00, 0x00, 0x2a, 0x00, 0x2a, 0x00, 0x00, 0x2a, 0x2a, 0x2a, 0x00,
            0x00, 0x2a, 0x2a, 0x00, 0x2a, 0x15, 0x00, 0x2a, 0x2a, 0x2a, 0x15, 0x15, 0x15, 0x15,
            0x15, 0x3f, 0x15, 0x3f, 0x15, 0x15, 0x3f, 0x3f, 0x3f, 0x15, 0x15, 0x3f, 0x15, 0x3f,
            0x3f, 0x3f, 0x15, 0x3f, 0x3f, 0x3f,
        ];
        out(0x3C6, 0xFF); // PEL mask
        out(0x3C8, 0); // DAC write index = 0
        for _ in 0..4 {
            for byte in PAL16 {
                out(0x3C9, byte);
            }
        }

        // Attribute controller
        const ACTL: [u8; 20] = [
            0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x14, 0x07, 0x38, 0x39, 0x3a, 0x3b, 0x3c, 0x3d,
            0x3e, 0x3f, 0x0c, 0x00, 0x0f, 0x08,
        ];
        let attr_write = |index: u8, val: u8| {
            let _ = inp(0x3DA);
            out(0x3C0, index);
            out(0x3C0, val);
        };
        for (i, v) in ACTL.iter().enumerate() {
            attr_write(i as u8, *v);
        }
        attr_write(0x14, 0x00);

        // Sequencer: reg0=0x03, затем regs 1..4 = sequ_03
        const SEQU: [u8; 4] = [0x00, 0x03, 0x00, 0x02];
        out(0x3C4, 0x00);
        out(0x3C5, 0x03);
        for (i, v) in SEQU.iter().enumerate() {
            out(0x3C4, (i + 1) as u8);
            out(0x3C5, *v);
        }

        // Graphics controller grdc_01
        const GRDC: [u8; 9] = [0x00, 0x00, 0x00, 0x00, 0x00, 0x10, 0x0e, 0x0f, 0xff];
        for (i, v) in GRDC.iter().enumerate() {
            out(0x3CE, i as u8);
            out(0x3CF, *v);
        }

        // CRTC crtc_03 (снять write-protection регистров 0x00-0x07 через 0x11)
        const CRTC: [u8; 25] = [
            0x5f, 0x4f, 0x50, 0x82, 0x55, 0x81, 0xbf, 0x1f, 0x00, 0x4f, 0x0d, 0x0e, 0x00, 0x00,
            0x00, 0x00, 0x9c, 0x8e, 0x8f, 0x28, 0x1f, 0x96, 0xb9, 0xa3, 0xff,
        ];
        out(0x3D4, 0x11);
        out(0x3D5, 0x00);
        for (i, v) in CRTC.iter().enumerate() {
            out(0x3D4, i as u8);
            out(0x3D5, *v);
        }

        out(0x3C2, 0x67); // misc register: цветной CRTC, RAM enable

        // включить вывод видео (attribute index, бит 5)
        let _ = inp(0x3DA);
        out(0x3C0, 0x20);

        // Шрифт 8x16 в plane 2 (процедура stdvga_load_font из SeaBIOS):
        // VBE-графика bootloader'а шрифт не сохраняла, грузим свой.
        let sequ = |idx: u8, val: u8| {
            out(0x3C4, idx);
            out(0x3C5, val);
        };
        let grdc = |idx: u8, val: u8| {
            out(0x3CE, idx);
            out(0x3CF, val);
        };
        sequ(0x00, 0x01);
        sequ(0x02, 0x04); // write plane 2
        sequ(0x04, 0x07); // memory mode: extended, no odd/even
        sequ(0x00, 0x03);
        grdc(0x04, 0x02); // read plane 2
        grdc(0x05, 0x00);
        grdc(0x06, 0x04); // окно A0000
        let font_dst = (physical_memory_offset + 0xA0000) as *mut u8;
        // SeaBIOS: dest + glyph_index*32 (страйд 32, не 16!)
        for glyph in 0..256usize {
            for row in 0..16usize {
                let byte = crate::vga_font::FONT8X16[glyph * 16 + row];
                core::ptr::write_volatile(font_dst.add(glyph * 32 + row), byte);
            }
        }
        sequ(0x00, 0x01);
        sequ(0x02, 0x03); // write planes 0+1 (текст)
        sequ(0x04, 0x03);
        sequ(0x00, 0x03);
        grdc(0x06, 0x0E); // окно B8000
        grdc(0x04, 0x00);
        grdc(0x05, 0x10);
    }
}

pub static WRITER: Spinlock<Writer> = Spinlock::new(Writer::new());

/// Bootloader 0.11 не делает identity-mapping видеопамяти:
/// 0xb8000 доступен только как phys_offset + 0xb8000.
/// Вызывать первым делом в kernel_main, до первого println!.
pub fn set_vga_base(physical_memory_offset: u64) {
    let mut writer = WRITER.lock();
    writer.buffer = (physical_memory_offset + VGA_BUFFER_ADDR as u64) as *mut Buffer;
    writer.clear();
}

pub fn print(args: fmt::Arguments) {
    interrupts::without_interrupts(|| {
        let _ = WRITER.lock().write_fmt(args);
    });
}

#[macro_export]
macro_rules! print {
    ($($arg:tt)*) => ($crate::vga_buffer::print(format_args!($($arg)*)));
}

#[macro_export]
macro_rules! println {
    () => ($crate::print!("\n"));
    ($($arg:tt)*) => ($crate::print!("{}\n", format_args!($($arg)*)));
}
