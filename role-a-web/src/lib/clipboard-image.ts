export function clipboardImage(clipboard: DataTransfer): File | undefined {
  return Array.from(clipboard.files).find((file) => file.type.startsWith("image/"))
    ?? Array.from(clipboard.items).find((item) => item.kind === "file" && item.type.startsWith("image/"))?.getAsFile()
    ?? undefined;
}
