/** Questions a visitor can tap on a published jam: general ones, in the language of the notes, until the jam has its own. */
const CJK = /[㐀-鿿]/;

export function generalQuestions(noteTitles: string[]): string[] {
  const first = noteTitles[0];
  if (noteTitles.some((title) => CJK.test(title))) {
    return [first ? `“${first}”里最重要的一点是什么？` : '这里最重要的一点是什么？', '如果我想用在自己身上，第一步做什么？', '给我三条可以马上做的建议'];
  }
  return [first ? `What is the main point of “${first}”?` : 'What is the main point here?', 'Where would I start if I wanted to apply this myself?', 'Give me three things I can do today'];
}
