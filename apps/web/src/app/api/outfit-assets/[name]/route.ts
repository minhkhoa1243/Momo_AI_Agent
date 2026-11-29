import { readFile } from "node:fs/promises";
import { resolve } from "node:path";

const validAssetPattern = /^[a-z0-9_]+\.png$/i;

export async function GET(_: Request, { params }: { params: Promise<{ name: string }> }) {
  const { name } = await params;
  if (!validAssetPattern.test(name)) {
    return new Response("Not found", { status: 404 });
  }
  const path = resolve(process.cwd(), "../../services/agent/.data/products", name);
  try {
    const image = await readFile(path);
    return new Response(image, {
      headers: {
        "Content-Type": "image/png",
        "Cache-Control": "public, max-age=3600"
      }
    });
  } catch {
    return new Response("Not found", { status: 404 });
  }
}
