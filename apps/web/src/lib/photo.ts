import { fitSize, PHOTO_SIDE } from "./chatFiles";

const THUMB_SIDE = 320;
const MAX_THUMB = 40_000; // characters; the server keeps no bigger one

/** A photo made ready to send: turned upright, at most 2,000 px, as JPG (without the place it was taken), and a small one for the chat. */
export async function readyPhoto(file: Blob): Promise<{ photo: Blob; thumb: string }> {
  const picture = await createImageBitmap(file, { imageOrientation: "from-image" });
  try {
    const big = draw(picture, PHOTO_SIDE);
    const photo = await new Promise<Blob | null>((done) => big.toBlob(done, "image/jpeg", 0.88));
    if (!photo) throw new Error("no picture");
    let thumb = "";
    for (let side = THUMB_SIDE; side >= 80; side /= 2) {
      thumb = draw(picture, side).toDataURL("image/jpeg", 0.7);
      if (thumb.length <= MAX_THUMB) break;
    }
    return { photo, thumb };
  } finally {
    picture.close();
  }
}

function draw(picture: ImageBitmap, side: number): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  [canvas.width, canvas.height] = fitSize(picture.width, picture.height, side);
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("no canvas");
  ctx.fillStyle = "#fff"; // a see-through PNG would turn black as JPG
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(picture, 0, 0, canvas.width, canvas.height);
  return canvas;
}
