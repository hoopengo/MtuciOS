#![no_std]
#![no_main]
#![feature(abi_x86_interrupt)]

extern crate alloc;

#[macro_use]
mod serial;
#[macro_use]
mod vga_buffer;
mod allocator;
mod gdt;
mod interrupts;
mod memory;
mod task;
mod vga_font;

use bootloader_api::config::{BootloaderConfig, Mapping};
use bootloader_api::{entry_point, BootInfo};
use core::panic::PanicInfo;
use x86_64::structures::paging::Translate;
use x86_64::VirtAddr;

/// Конфиг bootloader 0.11: включаем offset-mapping физической памяти —
/// без него OffsetPageTable не сможет ходить по таблицам страниц.
static BOOTLOADER_CONFIG: BootloaderConfig = {
    let mut config = BootloaderConfig::new_default();
    config.mappings.physical_memory = Some(Mapping::FixedAddress(0xffff_8000_0000_0000));
    config.kernel_stack_size = 100 * 1024;
    config
};

entry_point!(kernel_main, config = &BOOTLOADER_CONFIG);

pub fn halt_loop() -> ! {
    loop {
        x86_64::instructions::hlt();
    }
}

fn kernel_main(boot_info: &'static mut BootInfo) -> ! {
    serial::init();
    // VGA доступна только через offset-mapping физической памяти (см. vga_buffer).
    let phys_offset_early = boot_info
        .physical_memory_offset
        .as_ref()
        .copied()
        .unwrap_or(0);
    vga_buffer::set_vga_base(phys_offset_early);
    vga_buffer::set_text_mode_3(phys_offset_early);
    // Ядро загружено bootloader'ом, panic handler уже работает (см. внизу).
    println!("MTUCI OS - Rust kernel (os.phil-opp.com)");
    serial_println!(
        "MTUCI OS booted. Memory regions: {}",
        boot_info.memory_regions.len()
    );

    // VGA text mode уже работает — это сообщение выше.

    // GDT+TSS (IST для double fault), IDT, затем проверка breakpoint.
    gdt::init();
    interrupts::init_idt();
    println!("GDT and IDT loaded");
    serial_println!("GDT and IDT loaded");
    x86_64::instructions::interrupts::int3();
    println!("Breakpoint exception handled, execution resumed");

    // PIC 8259, timer IRQ0, keyboard IRQ1, затем sti.
    interrupts::init_pic();
    x86_64::instructions::interrupts::enable();
    println!("Hardware interrupts initialized");
    serial_println!("Hardware interrupts initialized");

    // Paging по таблице из BootInfo + heap.
    let physical_memory_offset = *boot_info
        .physical_memory_offset
        .as_ref()
        .expect("physical memory mapping must be enabled in BootloaderConfig");
    let usable_mb = memory::frame_allocator::usable_memory_mb(&boot_info.memory_regions);
    println!(
        "Usable RAM: {} MiB, phys offset: {:#x}",
        usable_mb, physical_memory_offset
    );
    serial_println!("Usable RAM: {} MiB", usable_mb);

    let mut mapper = memory::init(physical_memory_offset);
    let regions: &'static [bootloader_api::info::MemoryRegion] = &boot_info.memory_regions;
    let mut frame_allocator = memory::frame_allocator::BootInfoFrameAllocator::new(regions);
    memory::init_heap(&mut mapper, &mut frame_allocator).expect("heap initialization failed");

    let heap_phys = mapper
        .translate_addr(VirtAddr::new(memory::HEAP_START))
        .expect("heap page must be mapped");
    println!(
        "Heap mapped: {:#x} -> phys {:#x}, frames used: {}",
        memory::HEAP_START,
        heap_phys.as_u64(),
        frame_allocator.allocated_frames()
    );
    serial_println!("Heap mapped at {:#x}", memory::HEAP_START);

    // Проверка кучи: Box/String/Vec живут на нашем аллокаторе.
    let boxed = alloc::boxed::Box::new(41 + 1);
    let mut heap_string = alloc::string::String::from("heap works");
    heap_string.push_str("!");
    let heap_vec: alloc::vec::Vec<u32> = (0..3).collect();
    println!("Box/String/Vec: {} {} {:?}", boxed, heap_string, heap_vec);
    drop(heap_vec);
    drop(heap_string);
    drop(boxed);

    // Async-задача печати клавиш в SimpleExecutor; ввод — с клавиатуры QEMU.
    println!("Executor running: type on the keyboard");
    serial_println!("Keyboard task ready");
    let mut executor = task::SimpleExecutor::new();
    executor.spawn(task::Task::new(task::keyboard::print_keypresses()));
    executor.run();
}

#[panic_handler]
fn panic(info: &PanicInfo) -> ! {
    println!("\nPANIC: {}", info);
    serial_println!("\nPANIC: {}", info);
    halt_loop()
}
