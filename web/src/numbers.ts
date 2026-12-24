// Sayı alanları: boş metin 0 değil "geçersiz"dir (NaN); alan silinirken 0'a dönmez.
export const numValue = (text: string) => (text.trim() === '' ? NaN : Number(text))
export const numText = (x: number) => (Number.isFinite(x) ? x : '')
