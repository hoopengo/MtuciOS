# Операционная система на Rust — проект по руководству «Writing an OS in Rust»

Минимальное 64-битное ядро для x86_64, написанное по серии статей
**[Writing an OS in Rust](https://os.phil-opp.com/)** (Philipp Oppermann),
без добавления функциональности сверх руководства: каждое реализованное
средство — из соответствующего поста серии.

![Экран загрузки](docs/screenshot-boot.png)

## Этапы проекта по постам блога

| Этап (пост блога) | Что сделано | Файлы |
|-------------------|-------------|-------|
| Freestanding Rust Binary, Minimal Rust Kernel | `no_std`/`no_main`-ядро, точка входа bootloader, panic handler, BIOS-образ | `kernel/src/main.rs`, `tools/` |
| VGA Text Mode | Текстовый буфер 0xb8000 (80×25), цвета, `print!`/`println!` | `kernel/src/vga_buffer.rs`, `kernel/src/vga_font.rs` |
| Testing | Вывод в serial-порт COM1, headless-проверка загрузки | `kernel/src/serial.rs`, `tools` (`smoke`) |
| CPU Exceptions, Double Faults | GDT+TSS с IST-стеком, IDT, обработчики breakpoint/page fault/double fault | `kernel/src/gdt.rs`, `kernel/src/interrupts.rs` |
| Hardware Interrupts | PIC 8259 (векторы 32/40), timer IRQ0, keyboard IRQ1, очередь scancode | `kernel/src/interrupts.rs`, `kernel/src/task/keyboard.rs` |
| Paging Implementation | OffsetPageTable, frame allocator по memory map из BootInfo | `kernel/src/memory/` |
| Heap Allocation, Allocator Designs | Куча 100 KiB, linked-list allocator, `Box`/`String`/`Vec` | `kernel/src/memory/mod.rs`, `kernel/src/allocator.rs` |
| Async/Await | SimpleExecutor, Waker, async-задача печати клавиш | `kernel/src/task/` |

![Печать клавиш](docs/screenshot-keyboard.png)

## Как запустить

Требования: Rust (nightly подтянется сам из `rust-toolchain.toml`:
нужен `abi_x86_interrupt` и компоненты `rust-src`/`llvm-tools` для
сборки bootloader 0.11), QEMU (`qemu-system-x86_64`).

```bash
make run      # QEMU с графическим окном: печатаем на клавиатуре
make smoke    # headless-проверка: QEMU без окна, сверка serial-лога
make build    # только сборка ядра для x86_64-unknown-none
```

`make run` сам собирает ядро, создаёт BIOS-образ `target/bios.img`
(хост-утилита `tools` на крейте `bootloader`) и запускает QEMU.
После загрузки ядро выполняет инициализацию из постов блога,
выводит статус каждого этапа и печатает вводимые символы
(поведение финального поста «Async/Await»).

Отчёт по проекту: `Отчёт_ОС_Rust.docx` (генератор — `scripts/make_report.py`).

## Структура

```
kernel/src/main.rs          точка входа, порядок инициализации по постам блога
kernel/src/serial.rs        COM1 0x3F8 (16550 UART)
kernel/src/vga_buffer.rs    VGA text mode + переключение режима 3
kernel/src/vga_font.rs      шрифт 8x16
kernel/src/gdt.rs           GDT, TSS, IST-стек double fault
kernel/src/interrupts.rs    IDT, исключения, PIC, таймер, клавиатура IRQ
kernel/src/memory/          OffsetPageTable, frame allocator, heap init
kernel/src/allocator.rs     глобальный аллокатор (linked_list_allocator)
kernel/src/task/            SimpleExecutor + async-клавиатура
tools/src/main.rs           хост-утилита: сборка образа и запуск QEMU
```

## Технические отличия от текста блога

Серия написана под старые версии крейтов; функциональность проекта та же,
но на актуальных API (bootloader 0.11, x86_64 0.15, pc-keyboard 0.7)
несколько мест устроены иначе:

1. **Образ диска** создаёт хост-утилита `tools` через
   `bootloader::BiosBoot::create_disk_image` (в блоге — внешний `bootimage`).
2. **Offset-mapping**: в `BootloaderConfig` ядро просит bootloader
   замаппить всю физическую память по `0xffff_8000_0000_0000`; через этот
   offset `OffsetPageTable` ходит по таблицам страниц, а ядро обращается
   к видеопамяти (identity-mapping 0xb8000 в новом bootloader нет).
3. **Текстовый режим**: bootloader оставляет VBE-графику 1280×720, где
   запись в 0xb8000 не видна. Поэтому ядро отключает Bochs DISPI
   (порты 0x1CE/0x1CF), программирует регистры VGA в режим 3 по таблице
   SeaBIOS и загружает шрифт 8×16 в плоскость 2 (страйд глифов — 32 байта).
