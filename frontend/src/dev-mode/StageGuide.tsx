import { Icon } from '@/ui';
import { WorkTag } from './WorkTag';
import type { CatalogStep, Pipeline, WorkBy } from './types';
import s from './StageGuide.module.css';

interface Stage { key: string; title: string; asks?: string; takes?: string; gives?: string; steps: CatalogStep[] }

/**
 * A pipeline as designed, stage by stage: the question each stage answers, what it takes and gives, who does the work,
 * and, one click away, its steps and the function behind each. A pipeline without stages lists its steps.
 */
export function StageGuide({ pipeline }: { pipeline: Pipeline }) {
  const staged = !!pipeline.agents?.length;
  const stages: Stage[] = staged
    ? pipeline.agents!.map((a) => ({ key: a.key, title: a.title, asks: a.asks ?? a.note, takes: a.takes, gives: a.gives, steps: pipeline.steps.filter((x) => x.agent === a.key) }))
    : pipeline.steps.map((x) => ({ key: x.key, title: x.title, asks: x.does, steps: [x] }));
  return (
    <ol className={s.guide} aria-label={`${pipeline.title}, stage by stage`}>
      {stages.map((st, i) => {
        const by = [...new Set(st.steps.map((x) => x.by).filter((b): b is WorkBy => !!b))];
        return (
          <li key={st.key} className={s.stage}>
            <span className={s.marker} aria-hidden>{i + 1}</span>
            <div className={s.body}>
              <div className={s.head}>
                <h3 className={s.title}>{st.title}</h3>
                {by.length ? <span className={s.tags}>{by.map((b) => <WorkTag key={b} by={b} />)}</span> : null}
              </div>
              {st.asks ? <p className={s.asks}>{st.asks}</p> : null}
              {st.takes || st.gives ? (
                <dl className={s.io}>
                  {st.takes ? <div className={s.ioRow}><dt>Takes</dt><dd>{st.takes}</dd></div> : null}
                  {st.gives ? <div className={s.ioRow}><dt>Gives</dt><dd>{st.gives}</dd></div> : null}
                </dl>
              ) : null}
              {staged ? (
                <details className={s.how}>
                  <summary className={s.howSum}><Icon name="chevron-right" size={14} />{st.steps.length === 1 ? 'The step' : `The ${st.steps.length} steps`}</summary>
                  <ol className={s.steps}>
                    {st.steps.map((x) => (
                      <li key={x.key} className={s.step}>
                        <div className={s.stepHead}><span className={s.stepTitle}>{x.title}</span>{x.by ? <WorkTag by={x.by} /> : null}</div>
                        <p className={s.does}>{x.does}</p>
                        <p className={s.where}><code>{x.where}</code></p>
                      </li>
                    ))}
                  </ol>
                </details>
              ) : <p className={s.where}><code>{st.steps[0].where}</code></p>}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
