'use client';

import { LineChart } from '@/components/chart-figures';
import { fmtWithUnit } from '@/lib/chart-format';
import { messages } from '@/lib/messages';

import { Badge } from './kpi-badge';
import type { DashboardCard } from './kpi-card';

/**
 * 480px metric drawer that slides in from the right (`prototype/dashboard.html`
 * → `drawer` / `open()`). Renders a scrim + drawer absolutely positioned within
 * `.dscreen` (`position:relative; overflow:hidden`), mirroring prototype
 * `.mainc`. When closed, `transform: translateX(100%)` slides it off-screen;
 * when open, `transform: none` brings it into view.
 */
interface MetricDrawerProps {
  open: boolean;
  card: DashboardCard;
  onClose: () => void;
}

export function MetricDrawer({ open, card, onClose }: MetricDrawerProps) {
  if (!open) return null;

  const { series } = card;
  const labels = series?.labels ?? [];
  const values = series?.values ?? [];
  const type = series?.type ?? 'usdk';
  const previousPeriod = labels.at(-2);

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside
        className={`drawer ${open ? 'open' : ''}`}
        aria-label="Metric details"
      >
        <div className="dh">
          <div style={{ flex: 1 }}>
            <h2>{card.label}</h2>
            <div className="ku">
              {card.units}, {card.period}
            </div>
          </div>
          <button
            className="ib"
            onClick={onClose}
            aria-label={messages.dashboard.closeDetails}
          >
            <svg
              viewBox="0 0 24 24"
              width="12"
              height="12"
              fill="none"
              stroke="currentColor"
              strokeWidth={1.5}
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M6 6l12 12M18 6 6 18" />
            </svg>
          </button>
        </div>
        <div className="db">
          <div>
            <div className="kv num">{card.value}</div>
            <div className="kd" style={{ marginTop: 6 }}>
              {card.delta ? (
                <>
                  <Badge
                    tone={card.delta.good ? 'ok' : 'bad'}
                    direction={card.delta.down ? 'down' : 'up'}
                  >
                    {card.delta.text}
                  </Badge>
                  {previousPeriod ? (
                    <span>{messages.dashboard.vsPrevious(previousPeriod)}</span>
                  ) : null}
                </>
              ) : null}
            </div>
          </div>
          {card.stale ? (
            <div className="notice warn">
              <svg className="i" aria-hidden="true">
                <use href="#sp" />
              </svg>
              <span>{messages.dashboard.staleNotice}</span>
            </div>
          ) : null}
          <figure className="fcard" style={{ border: 0, padding: 0 }}>
            <LineChart
              labels={labels}
              values={values}
              type={type}
              ariaLabel={`Line chart of ${card.label.toLowerCase()}, ${labels.map((label) => `${label} ${card.units}`).join(', ')}.`}
            />
          </figure>
          <div className="fig" tabIndex={0}>
            <table>
              <thead>
                <tr>
                  <th scope="col">{messages.dashboard.columns.lineItem}</th>
                  <th scope="col" className="r num">
                    {card.label}
                  </th>
                </tr>
              </thead>
              <tbody>
                {labels.map((label, i) => (
                  <tr key={label}>
                    <td>{label}</td>
                    <td className="r num">
                      {fmtWithUnit(type, values[i] ?? 0)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {card.how ? (
            <p className="ku">{card.how}</p>
          ) : null}
          <div>
            <h3>{messages.dashboard.sourcesHeading}</h3>
            <ul className="srcl">
              {card.sources.map(([document, detail], index) => (
                <li key={index}>
                  <svg className="i" aria-hidden="true">
                    <use href="#doc" />
                  </svg>
                  {document}
                  <span>{detail}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
        <div className="df">
          <a className="btn" href="/ask">
            {messages.dashboard.askAboutThisMetric}
          </a>
        </div>
      </aside>
    </>
  );
}
