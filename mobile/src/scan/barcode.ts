/** EAN-13 (also how UPC-A is often reported), EAN-8 and UPC-A are all digits. */
const BARCODE_NUMBER = /^(\d{8}|\d{12}|\d{13})$/;

export function isBarcodeNumber(value: string): boolean {
  return BARCODE_NUMBER.test(value);
}
