import { BY_LABEL, type WorkBy } from './types';
import s from './WorkTag.module.css';

/** Who does the work in a step. Plain code is quiet; a language model call stands out, because it is the part that can be wrong. */
export function WorkTag({ by }: { by: WorkBy }) {
  return <span className={s.tag} data-by={by}>{BY_LABEL[by] ?? by}</span>;
}
