"""Analyze a WER minidump: print the exception record, the faulting thread's
context, and a stack scan mapping return addresses to modules.

Usage: python tools/analyze_dump.py <dump file>
"""
import sys

from minidump.minidumpfile import MinidumpFile


def find_module(modules, addr):
    for m in modules:
        if m.baseaddress <= addr < m.baseaddress + m.size:
            return m
    return None


def main(path):
    mf = MinidumpFile.parse(path)
    reader = mf.get_reader()

    modules = mf.modules.modules

    exc = mf.exception
    if exc is None or not exc.exception_records:
        print("No exception stream in dump")
        return
    rec = exc.exception_records[0]
    print(f"Exception code: {rec.ExceptionRecord.ExceptionCode!r}")
    print(f"Exception address: {hex(rec.ExceptionRecord.ExceptionAddress)}")
    m = find_module(modules, rec.ExceptionRecord.ExceptionAddress)
    if m:
        print(f"  -> in module {m.name} +{hex(rec.ExceptionRecord.ExceptionAddress - m.baseaddress)}")
    print(f"Faulting thread id: {rec.ThreadId}")

    # find the faulting thread's stack
    thread = None
    for t in mf.threads.threads:
        if t.ThreadId == rec.ThreadId:
            thread = t
            break
    if thread is None:
        print("Faulting thread not found in dump")
        return

    stack_start = thread.Stack.StartOfMemoryRange
    stack_size = thread.Stack.DataSize
    print(f"\nStack range: {hex(stack_start)} size {hex(stack_size)}")

    buf = reader.read(stack_start, stack_size)

    # scan stack for addresses that fall inside executable module ranges
    print("\nStack scan (return addresses -> modules), top of stack first:")
    seen = []
    for off in range(0, len(buf) - 8, 8):
        val = int.from_bytes(buf[off:off + 8], "little")
        m = find_module(modules, val)
        if m:
            name = m.name.split("\\")[-1]
            seen.append((off, val, name, val - m.baseaddress))
    for off, val, name, rel in seen[:80]:
        print(f"  sp+{off:#07x}  {val:#018x}  {name} +{rel:#x}")


if __name__ == "__main__":
    main(sys.argv[1])
