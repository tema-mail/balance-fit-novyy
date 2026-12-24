/**
 * Метки блоков страницы для редактора (site-editor, слой «Блоки»).
 * Блок на странице обёрнут парой HTML-комментариев: <!--blk:<id>|<название>--> … <!--/blk-->.
 * Комментарии не меняют разметку и стили; редактор по ним переставляет и скрывает блоки в собранном HTML.
 */
const plain = (s: string) => s.replace(/<[^>]*>/g, ' ').replace(/&nbsp;/g, ' ').replace(/\s+/g, ' ').trim();

/** Текст, безопасный внутри комментария: без «--», «|» и угловых скобок. */
const safe = (s: string) => plain(s).replace(/-{2,}/g, '–').replace(/[|<>]/g, ' ').trim();

/** id блока: латиница, цифры, дефис, подчёркивание – остальное в дефис. */
export const blkId = (s: string) => s.replace(/[^a-zA-Z0-9_-]+/g, '-').replace(/^-+|-+$/g, '') || 'blk';

/** Название блока для списка в редакторе: «Тип: начало текста» не длиннее 60 знаков. */
export function blkName(kind: string, text = ''): string {
  const t = safe(text);
  const full = t ? `${kind}: ${t}` : kind;
  return full.length > 60 ? full.slice(0, 59).trimEnd() + '…' : full;
}

export const blkOpen = (id: string, name: string) => `<!--blk:${blkId(id)}|${safe(name)}-->`;
export const BLK_CLOSE = '<!--/blk-->';
