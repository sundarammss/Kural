export const enrollmentSentences = {
  en: [
    "She had your dark suit in greasy wash water all year.",
    "Don't ask me to carry an oily rag like that.",
    "The quick brown fox jumps over the lazy dog.",
    "Bright stars shine above the quiet village.",
    "The young boy watched the birds fly across the blue sky.",
    "We enjoyed fresh vegetables and warm bread for lunch.",
  ],
} satisfies Record<string, readonly string[]>;

export function selectSentences(
  pool: readonly string[] = enrollmentSentences.en,
) {
  const remaining = [...new Set(pool)];
  if (remaining.length < 3)
    throw new Error("Enrollment needs three distinct sentences.");

  return Array.from({ length: 3 }, () => {
    const index = Math.floor(Math.random() * remaining.length);
    return remaining.splice(index, 1)[0];
  });
}
