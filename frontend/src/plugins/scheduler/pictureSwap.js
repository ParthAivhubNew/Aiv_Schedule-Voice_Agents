// A post's picture is kept twice: imageUrl, and first in media, which is the one the cards show.
export function withPicture(row, imageUrl) {
  const media = row.media || [];
  if (!media.length || media[0].kind === "video" || media[0].url === imageUrl) return { ...row, imageUrl };
  return { ...row, imageUrl, media: [{ url: imageUrl, kind: "image" }, ...media.slice(1)] };
}
