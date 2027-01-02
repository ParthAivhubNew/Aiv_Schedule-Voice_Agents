export const MAX_FILES = 10;
export const MAX_BYTES = 20 * 1024 * 1024;

// Which of the chosen files still fit beside the ones already on the email, and what to say about the rest.
export function fitFiles(had, chosen) {
  let total = had.reduce((n, f) => n + (f.size || 0), 0);
  const take = [];
  const many = [];
  const big = [];
  chosen.forEach((f) => {
    if (had.length + take.length >= MAX_FILES) many.push(f.name);
    else if (total + f.size > MAX_BYTES) big.push(f.name);
    else { take.push(f); total += f.size; }
  });
  const problem = [
    many.length ? `An email can have up to ${MAX_FILES} attachments. Not added: ${many.join(", ")}.` : "",
    big.length ? `Attachments can be up to 20 MB together. Not added: ${big.join(", ")}.` : "",
  ].filter(Boolean).join(" ");
  return { take, problem };
}
