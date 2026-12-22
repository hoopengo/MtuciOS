//! Глобальный аллокатор кучи (посты «Paging Implementation», «Heap Allocation»): linked-list allocator
//! из крейта `linked_list_allocator` (дизайн из поста Allocator Designs).

use linked_list_allocator::LockedHeap;

#[global_allocator]
static ALLOCATOR: LockedHeap = LockedHeap::empty();

pub fn locked_heap() -> &'static LockedHeap {
    &ALLOCATOR
}
