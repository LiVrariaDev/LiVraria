// 会話の推薦で返った本を、選書の本（枠付き）と、ほかに見つかった本に分ける（node --test で確かめる）。

/**
 * v2 は選書の本（recommendation_slot あり、最大3冊）の後に、ほかの候補（recommendation_slot が null）を返す。
 * v1 の本には枠がないので、枠付きの本が1冊もなければ、全部を選書の本として扱う（今までどおりの表示）。
 *
 * @returns {{picks: object[], others: object[]}}
 */
export const splitRecommendedBooks = (books) => {
  const list = Array.isArray(books) ? books : [];
  const hasSlot = (book) => Boolean(book && book.recommendation_slot);
  if (!list.some(hasSlot)) return { picks: list, others: [] };
  return {
    picks: list.filter(hasSlot),
    others: list.filter((book) => !hasSlot(book)),
  };
};
