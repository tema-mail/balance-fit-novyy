/**
 * Метки блоков для главной Адмирала. Страница – один HTML (src/admiral/admiral-tilda.html), секции в нём
 * разделены комментариями «<!-- ========== НАЗВАНИЕ ========== -->». Здесь эти комментарии превращаются в метки
 * блоков редактора (src/lib/blk.ts); шапка и подвал блоками не считаются. Сам HTML-файл не меняется.
 */
import { blkOpen, BLK_CLOSE } from './blk';

const SECTIONS: Record<string, [id: string, name: string]> = {
  'ПЕРВЫЙ ЭКРАН': ['hero', 'Первый экран'],
  'СВОБОДА ЗАНИМАТЬСЯ СОБОЙ': ['free', 'Свобода заниматься собой'],
  'ПРЕИМУЩЕСТВА': ['adv', 'Преимущества'],
  'ФИТНЕС-ЗОНЫ': ['zones', 'Фитнес-зоны'],
  'ГАЛЕРЕЯ': ['gallery', 'Галерея'],
  'КЛУБНЫЕ КАРТЫ': ['cards', 'Клубные карты'],
  'ГОСТЕВОЙ ВИЗИТ': ['guest', 'Гостевой визит'],
  'КОНТАКТЫ': ['contacts', 'Контакты'],
};

export function markAdmiral(html: string): string {
  let open = false;
  let marked = 0;
  const out = html.replace(/<!-- =+ ([^=(]+?)(?: \([^)]*\))? =+ -->/g, (whole, title: string) => {
    const hit = SECTIONS[title.trim()];
    const close = open ? BLK_CLOSE : '';
    open = Boolean(hit);
    if (!hit) return close + whole;
    marked += 1;
    return close + blkOpen(hit[0], hit[1]);
  });
  // Секцию переименовали или убрали – сборка падает, а не молча теряет блок в редакторе.
  if (marked !== Object.keys(SECTIONS).length || open) {
    throw new Error(`Адмирал: размечено секций ${marked} из ${Object.keys(SECTIONS).length} – проверьте комментарии в admiral-tilda.html`);
  }
  return out;
}
