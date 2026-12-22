//! Paging + frame allocator + heap (посты «Paging Implementation», «Heap Allocation»).
//!
//! Bootloader (bootloader 0.11) по конфигу из `main.rs` уже построил
//! offset-mapping всей физической памяти: `physical_memory_offset`
//! из BootInfo — база, от которой `OffsetPageTable` ходит по таблицам
//! страниц. Дальше ядро само: выделяет фреймы только из `Usable`
//! регионов BootInfo, маппит страницы кучи и отдаёт регион аллокатору.

pub mod frame_allocator;

use crate::allocator;
use x86_64::structures::paging::{
    FrameAllocator, Mapper, OffsetPageTable, Page, PageTableFlags, Size4KiB,
};
use x86_64::VirtAddr;

pub const HEAP_START: u64 = 0x_4444_4444_0000;
pub const HEAP_SIZE: usize = 100 * 1024;

pub fn init(physical_memory_offset: u64) -> OffsetPageTable<'static> {
    let (level_4_frame, _flags) = x86_64::registers::control::Cr3::read();
    // таблица L4 находится в физической памяти, доступной через offset-mapping
    let l4_addr = VirtAddr::new(physical_memory_offset + level_4_frame.start_address().as_u64());
    let level_4_table: &'static mut x86_64::structures::paging::PageTable =
        unsafe { &mut *l4_addr.as_mut_ptr() };
    unsafe { OffsetPageTable::new(level_4_table, VirtAddr::new(physical_memory_offset)) }
}

pub fn init_heap(
    mapper: &mut impl Mapper<Size4KiB>,
    frame_allocator: &mut frame_allocator::BootInfoFrameAllocator,
) -> Result<(), x86_64::structures::paging::mapper::MapToError<Size4KiB>> {
    let page_range = {
        let heap_start = VirtAddr::new(HEAP_START);
        let heap_end = heap_start + HEAP_SIZE as u64 - 1;
        let heap_start_page = Page::containing_address(heap_start);
        let heap_end_page = Page::containing_address(heap_end);
        Page::range_inclusive(heap_start_page, heap_end_page)
    };

    for page in page_range {
        let frame = frame_allocator
            .allocate_frame()
            .ok_or(x86_64::structures::paging::mapper::MapToError::FrameAllocationFailed)?;
        let flags = PageTableFlags::PRESENT | PageTableFlags::WRITABLE;
        unsafe {
            mapper.map_to(page, frame, flags, frame_allocator)?.ignore();
        }
    }

    unsafe {
        allocator::locked_heap()
            .lock()
            .init(HEAP_START as *mut u8, HEAP_SIZE);
    }
    Ok(())
}
