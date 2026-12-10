import { describe, expect, it } from 'vitest';
import { enqueueNoteOp, noteGroupName, sanitizeName, todayGroupName } from './noteService';

describe('sanitizeName', () => {
  it('strips characters Windows forbids in filenames', () => {
    expect(sanitizeName('a\\b/c:d*e?f"g<h>i|j')).toBe('abcdefghij');
  });

  it('collapses whitespace and trims edges', () => {
    expect(sanitizeName('  ประชุม   ทีม  ')).toBe('ประชุม ทีม');
  });

  it('removes trailing dots (invalid on Windows)', () => {
    expect(sanitizeName('note...')).toBe('note');
  });

  it('falls back when the name becomes empty', () => {
    expect(sanitizeName('***', 'โน้ตใหม่')).toBe('โน้ตใหม่');
    expect(sanitizeName('   ')).toBe('untitled');
  });

  it('keeps Thai names intact', () => {
    expect(sanitizeName('งานบริษัท')).toBe('งานบริษัท');
  });
});

describe('noteGroupName', () => {
  it('คืนชื่อโฟลเดอร์แม่ของโน้ต (กลุ่ม)', () => {
    expect(noteGroupName('C:\\Users\\x\\Documents\\Homebase\\งานบริษัท\\โน้ตใหม่.md')).toBe('งานบริษัท');
    expect(noteGroupName('C:\\Users\\x\\Documents\\Homebase\\2026-07-03\\meeting.md')).toBe('2026-07-03');
    expect(noteGroupName('/home/x/notes/กลุ่มA/note.md')).toBe('กลุ่มA');
  });

  it('path สั้นเกินกว่าจะมีกลุ่ม → null', () => {
    expect(noteGroupName('note.md')).toBeNull();
  });
});

describe('todayGroupName', () => {
  it('formats as YYYY-MM-DD with zero padding', () => {
    expect(todayGroupName(new Date(2026, 6, 2))).toBe('2026-07-02');
    expect(todayGroupName(new Date(2026, 0, 9))).toBe('2026-01-09');
  });
});

describe('enqueueNoteOp', () => {
  it('รันงานทีละตัวเรียงคิว งานที่ช้าไม่โดนงานถัดไปแซง', async () => {
    const order: string[] = [];
    const slow = enqueueNoteOp(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
      order.push('a');
    });
    const fast = enqueueNoteOp(async () => {
      order.push('b');
    });
    await Promise.all([slow, fast]);
    expect(order).toEqual(['a', 'b']); // b ต้องรอ a เสร็จก่อน แม้ a ช้ากว่า
  });

  it('งานที่พังไม่ทำให้คิวค้าง งานถัดไปยังรันต่อได้', async () => {
    await expect(enqueueNoteOp(async () => Promise.reject(new Error('boom')))).rejects.toThrow('boom');
    await expect(enqueueNoteOp(async () => 'ok')).resolves.toBe('ok');
  });
});
