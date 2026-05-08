/**
 * VM List görüntüleme yardımcıları.
 * Tek noktadan formatlama (admin & customer paneli aynı sonucu görsün).
 */

/**
 * Memory'i MB -> GB olarak formatlar.
 *  - 16384 MB -> "16"
 *  - 8192  MB -> "8"
 *  - 1024  MB -> "1"
 *  - 512   MB -> "0.5"
 *  - 768   MB -> "0.75"
 * Tam sayı ise ondalık gösterilmez; aksi halde 2 ondalık (gereksiz sıfırlar kırpılır).
 */
export function formatMemoryGB(memoryMb?: number | null): string {
  if (memoryMb === undefined || memoryMb === null) return '-';
  const gb = memoryMb / 1024;
  if (Number.isInteger(gb)) return String(gb);
  // 1.50 -> "1.5", 0.75 -> "0.75"
  return gb.toFixed(2).replace(/\.?0+$/, '');
}
