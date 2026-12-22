//! Frame allocator из memory map загрузчика (посты «Paging Implementation», «Heap Allocation»):
//! фреймы выдаются только из регионов `MemoryRegionKind::Usable`,
//! адреса выравниваются вверх до границы страницы 4 KiB.

use bootloader_api::info::{MemoryRegion, MemoryRegionKind};
use x86_64::structures::paging::{FrameAllocator, PhysFrame, Size4KiB};
use x86_64::PhysAddr;

pub struct BootInfoFrameAllocator {
    regions: &'static [MemoryRegion],
    next_region: usize,
    next_frame_addr: u64,
    allocated: u64,
}

impl BootInfoFrameAllocator {
    pub fn new(regions: &'static [MemoryRegion]) -> Self {
        BootInfoFrameAllocator {
            regions,
            next_region: 0,
            next_frame_addr: 0,
            allocated: 0,
        }
    }

    pub fn allocated_frames(&self) -> u64 {
        self.allocated
    }

    fn next_usable_frame(&mut self) -> Option<PhysFrame<Size4KiB>> {
        loop {
            let region = *self.regions.get(self.next_region)?;
            if region.kind != MemoryRegionKind::Usable {
                self.next_region += 1;
                self.next_frame_addr = 0;
                continue;
            }
            let aligned_start = align_up(region.start);
            if self.next_frame_addr < aligned_start {
                self.next_frame_addr = aligned_start;
            }
            if self.next_frame_addr == 0 {
                self.next_frame_addr = 4096; // фрейм 0 не выделяем (IVT/BIOS data)
            }
            if self.next_frame_addr >= region.end {
                self.next_region += 1;
                self.next_frame_addr = 0;
                continue;
            }
            let frame = PhysFrame::containing_address(PhysAddr::new(self.next_frame_addr));
            self.next_frame_addr += 4096;
            self.allocated += 1;
            return Some(frame);
        }
    }
}

fn align_up(addr: u64) -> u64 {
    (addr + 4095) & !0xfff
}

/// SAFETY: аллокатор выдаёт каждый фрейм ровно один раз и только
/// из Usable-регионов, отмеченных загрузчиком как свободные.
unsafe impl FrameAllocator<Size4KiB> for BootInfoFrameAllocator {
    fn allocate_frame(&mut self) -> Option<PhysFrame<Size4KiB>> {
        self.next_usable_frame()
    }
}

/// Сколько всего usable-памяти отдал загрузчик, в мегабайтах (для печати при загрузке).
pub fn usable_memory_mb(regions: &[MemoryRegion]) -> u64 {
    regions
        .iter()
        .filter(|r| r.kind == MemoryRegionKind::Usable)
        .map(|r| r.end - r.start)
        .sum::<u64>()
        / (1024 * 1024)
}
