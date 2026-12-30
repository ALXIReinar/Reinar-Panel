import { CopyButton } from '@/components/common/CopyButton';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';

// Минималистичный самодостаточный генератор QR-кода (Byte mode, ECC Level L, v1..v10)
const EC_BLOCKS: Array<[number, number, number]> = [
  // [version, dataCodewords, ecCodewordsPerBlock] (1 block for v1..v2, 1-2 blocks v3..v10 simplified)
  [1, 19, 7],
  [2, 34, 10],
  [3, 55, 15],
  [4, 80, 20],
  [5, 108, 26],
  [6, 136, 18],
];

const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
(() => {
  let x = 1;
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255] ?? 0;
})();

function gfMul(a: number, b: number): number {
  if (a === 0 || b === 0) return 0;
  return GF_EXP[(GF_LOG[a] ?? 0) + (GF_LOG[b] ?? 0)] ?? 0;
}

function rsGeneratorPoly(degree: number): number[] {
  let poly = [1];
  for (let i = 0; i < degree; i++) {
    const next = new Array<number>(poly.length + 1).fill(0);
    for (let j = 0; j < poly.length; j++) {
      next[j] = (next[j] ?? 0) ^ (poly[j] ?? 0);
      next[j + 1] = (next[j + 1] ?? 0) ^ gfMul(poly[j] ?? 0, GF_EXP[i] ?? 1);
    }
    poly = next;
  }
  return poly;
}

function rsRemainder(data: number[], ecLen: number): number[] {
  const gen = rsGeneratorPoly(ecLen);
  const res = new Array<number>(ecLen).fill(0);
  for (const b of data) {
    const factor = b ^ (res.shift() ?? 0);
    res.push(0);
    for (let i = 0; i < ecLen; i++) {
      res[i] = (res[i] ?? 0) ^ gfMul(gen[i + 1] ?? 0, factor);
    }
  }
  return res;
}

function buildQrMatrix(text: string): boolean[][] | null {
  const bytes = Array.from(new TextEncoder().encode(text));
  // Используем v1..v5 (1 RS блок, до 106 байт — хватает для всех sub URL)
  const spec = EC_BLOCKS.slice(0, 5).find(([, cap]) => bytes.length + 2 <= cap);
  if (!spec) return null;
  const [version, dataCap, ecLen] = spec;
  const size = version * 4 + 17;

  // Кодируем поток бит: Mode=0100 (byte), Len=8 бит, данные, терминатор, паддинг
  const bits: number[] = [];
  const pushBits = (val: number, len: number) => {
    for (let i = len - 1; i >= 0; i--) bits.push((val >> i) & 1);
  };
  pushBits(0b0100, 4);
  pushBits(bytes.length, 8);
  for (const b of bytes) pushBits(b, 8);
  const maxBits = dataCap * 8;
  pushBits(0, Math.min(4, maxBits - bits.length));
  while (bits.length % 8 !== 0) bits.push(0);
  const dataCodewords: number[] = [];
  for (let i = 0; i < bits.length; i += 8) {
    let byte = 0;
    for (let j = 0; j < 8; j++) byte = (byte << 1) | (bits[i + j] ?? 0);
    dataCodewords.push(byte);
  }
  const padBytes = [0xec, 0x11];
  let padIdx = 0;
  while (dataCodewords.length < dataCap) {
    dataCodewords.push(padBytes[padIdx % 2] ?? 0xec);
    padIdx += 1;
  }

  const ecCodewords = rsRemainder(dataCodewords, ecLen);
  const allCodewords = [...dataCodewords, ...ecCodewords];
  const allBits: number[] = [];
  for (const cw of allCodewords) {
    for (let i = 7; i >= 0; i--) allBits.push((cw >> i) & 1);
  }

  const grid: Array<Array<boolean | null>> = Array.from({ length: size }, () =>
    new Array<boolean | null>(size).fill(null),
  );
  const isFunc: boolean[][] = Array.from({ length: size }, () =>
    new Array<boolean>(size).fill(false),
  );

  const setModule = (r: number, c: number, dark: boolean, fn = true) => {
    if (r < 0 || c < 0 || r >= size || c >= size) return;
    const row = grid[r];
    const frow = isFunc[r];
    if (row) row[c] = dark;
    if (fn && frow) frow[c] = true;
  };

  const drawFinder = (top: number, left: number) => {
    for (let r = -1; r <= 7; r++) {
      for (let c = -1; c <= 7; c++) {
        const dark =
          r >= 0 &&
          r <= 6 &&
          c >= 0 &&
          c <= 6 &&
          (r === 0 || r === 6 || c === 0 || c === 6 || (r >= 2 && r <= 4 && c >= 2 && c <= 4));
        setModule(top + r, left + c, dark);
      }
    }
  };

  drawFinder(0, 0);
  drawFinder(0, size - 7);
  drawFinder(size - 7, 0);

  // Alignment pattern for v2..v5
  if (version >= 2) {
    const center = size - 7;
    for (let r = -2; r <= 2; r++) {
      for (let c = -2; c <= 2; c++) {
        const dark = Math.max(Math.abs(r), Math.abs(c)) !== 1;
        setModule(center + r, center + c, dark);
      }
    }
  }

  // Timing patterns
  for (let i = 8; i < size - 8; i++) {
    setModule(6, i, i % 2 === 0);
    setModule(i, 6, i % 2 === 0);
  }
  setModule(size - 8, 8, true); // Dark module

  // Reserve format info (ECC L = 01, Mask 0 = 000 -> format bits 111011111000100)
  const formatBits = 0b111011111000100;
  for (let i = 0; i < 6; i++) {
    const bit = Boolean((formatBits >> (14 - i)) & 1);
    setModule(8, i, bit);
    setModule(size - 1 - i, 8, bit);
  }
  setModule(8, 7, Boolean((formatBits >> 8) & 1));
  setModule(8, 8, Boolean((formatBits >> 7) & 1));
  setModule(7, 8, Boolean((formatBits >> 6) & 1));
  setModule(size - 7, 8, Boolean((formatBits >> 8) & 1));
  for (let i = 0; i < 6; i++) {
    const bit = Boolean((formatBits >> (5 - i)) & 1);
    setModule(5 - i, 8, bit);
    setModule(8, size - 6 + i, bit);
  }
  setModule(8, size - 8, Boolean((formatBits >> 7) & 1));
  setModule(8, size - 7, Boolean((formatBits >> 6) & 1));

  // Place data bits with mask 0: (r + c) % 2 === 0
  let bitIdx = 0;
  let upward = true;
  for (let col = size - 1; col >= 1; col -= 2) {
    if (col === 6) col = 5;
    for (let step = 0; step < size; step++) {
      const r = upward ? size - 1 - step : step;
      for (const dc of [0, -1]) {
        const c = col + dc;
        if (isFunc[r]?.[c]) continue;
        const bit = bitIdx < allBits.length ? Boolean(allBits[bitIdx]) : false;
        bitIdx += 1;
        const masked = (r + c) % 2 === 0 ? !bit : bit;
        setModule(r, c, masked, false);
      }
    }
    upward = !upward;
  }

  return grid.map((row) => row.map((cell) => Boolean(cell)));
}

interface QrCodeDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  value: string;
}

export function QrCodeDialog({ open, onOpenChange, title, value }: QrCodeDialogProps) {
  const { t } = useTranslation();
  const { size, pathData } = useMemo(() => {
    if (!open) return { size: 0, pathData: '' };
    const matrix = buildQrMatrix(value);
    if (!matrix) return { size: 0, pathData: '' };
    const chunks: string[] = [];
    for (let r = 0; r < matrix.length; r++) {
      const row = matrix[r];
      if (!row) continue;
      for (let c = 0; c < row.length; c++) {
        if (row[c]) chunks.push(`M${c},${r}h1v1h-1z`);
      }
    }
    return { size: matrix.length, pathData: chunks.join('') };
  }, [open, value]);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-sm overflow-hidden">
        <DialogHeader className="min-w-0 pr-6">
          <DialogTitle className="truncate">{title}</DialogTitle>
          <DialogDescription>{t('common.qr.description')}</DialogDescription>
        </DialogHeader>

        <div className="flex min-w-0 flex-col items-center gap-4 overflow-hidden py-2">
          {pathData ? (
            <div className="rounded-xl bg-white p-4 shadow-sm">
              <svg
                width="220"
                height="220"
                viewBox={`-2 -2 ${size + 4} ${size + 4}`}
                role="img"
                aria-label={t('common.qr.ariaLabel')}
              >
                <rect x="-2" y="-2" width={size + 4} height={size + 4} fill="#ffffff" />
                <path d={pathData} fill="#0d0d10" />
              </svg>
            </div>
          ) : (
            <p className="text-sm text-muted">{t('common.qr.tooLong')}</p>
          )}

          <div className="flex w-full min-w-0 items-center justify-between gap-2 rounded-md border border-border-subtle bg-elevated px-3 py-2 text-xs">
            <span className="min-w-0 flex-1 truncate font-mono text-secondary">{value}</span>
            <CopyButton value={value} compact />
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
