import React, { useEffect } from 'react';
import TeamIdentityCard from './TeamIdentityCard';

const rateText = (value) => Math.round(Number(value) || 0);

const DEFINITIONS = [
  ['Neutral pass rate', 'Share of pass calls in score- and clock-neutral situations.'],
  ['Runs on 1st & 10', 'How often the team runs on first down with ten yards to go.'],
  ['Blitz rate', 'Share of defensive calls that send extra pressure.'],
  ['Pressure rate', 'Share of dropbacks with a hurry, knockdown, or sack.'],
  ['Base front', 'Broad 3-4 or 4-3 personnel construction, not per-snap package use.'],
  ['Observed sample', 'This-game evidence only. Small streaks can be noisy; read the denominator.'],
  ['Chart-only estimates', 'Numeric cells from this team chart. Not conversion odds against a defense.'],
];

export default function ScoutingDrawer({ open, onClose, homeTeam, awayTeam, humanIsHome, briefing }) {
  useEffect(() => {
    if (!open) return undefined;
    const keyDown = (event) => {
      if (event.key === 'Escape') onClose?.();
    };
    window.addEventListener('keydown', keyDown);
    return () => window.removeEventListener('keydown', keyDown);
  }, [open, onClose]);

  if (!open) return null;
  const ownTeam = humanIsHome ? homeTeam : awayTeam;
  const opponentTeam = humanIsHome ? awayTeam : homeTeam;
  const ownLines = Array.isArray(briefing?.own_lines) ? briefing.own_lines : [];
  const opponentLines = Array.isArray(briefing?.opponent_lines) ? briefing.opponent_lines : [];
  const observed = Array.isArray(briefing?.observed_lines) ? briefing.observed_lines : [];
  const suggestions = Array.isArray(briefing?.suggestions) ? briefing.suggestions : [];
  const clockTip = briefing?.clock_tip || '';
  const ownProfile = ownTeam?.tendencies || null;
  const opponentProfile = opponentTeam?.tendencies || null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/60"
      onClick={onClose}
      data-testid="scouting-backdrop"
    >
      <aside
        className="h-full w-full max-w-lg overflow-y-auto border-l border-gray-700 bg-gray-900 p-4 text-sm text-gray-200 shadow-2xl"
        role="dialog"
        aria-modal="true"
        aria-label="Scouting details"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="text-xs font-bold uppercase tracking-wider text-amber-300">Scouting details</div>
            <h2 className="text-lg font-bold text-white">Team identity &amp; this-game reads</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-gray-600 px-2 py-1 text-xs text-gray-200 hover:border-amber-400"
          >
            Close
          </button>
        </div>

        <p className="mt-2 text-xs text-gray-400">
          Full coaching briefing, broad regular-season tendencies, and this-game reads. Observed
          numbers are from this game only and include their sample size.
        </p>

        {(ownLines.length > 0 || opponentLines.length > 0 || clockTip) && (
          <section className="mt-4 border-t border-gray-700 pt-3" aria-label="Current briefing">
            <h3 className="text-sm font-bold text-white">Current briefing</h3>
            <div className={`mt-2 grid gap-3 ${ownLines.length > 0 && opponentLines.length > 0 ? 'sm:grid-cols-2' : ''}`}>
              {ownLines.length > 0 && (
                <div>
                  <div className="text-[10px] font-semibold uppercase tracking-wide text-amber-300/80">Your side</div>
                  {ownLines.map((line, index) => (
                    <p key={`own-${index}`} className="mt-0.5 text-gray-200">{line}</p>
                  ))}
                </div>
              )}
              {opponentLines.length > 0 && (
                <div>
                  <div className="text-[10px] font-semibold uppercase tracking-wide text-amber-300/80">Opponent side</div>
                  {opponentLines.map((line, index) => (
                    <p key={`opp-${index}`} className="mt-0.5 text-gray-200">{line}</p>
                  ))}
                </div>
              )}
            </div>
            {clockTip && (
              <p className="mt-2 text-amber-200"><strong>Clock:</strong> {clockTip}</p>
            )}
          </section>
        )}

        {(ownProfile || opponentProfile) && (
          <div className="mt-3 space-y-2">
            <h3 className="text-sm font-bold text-white">Profiles</h3>
            {ownProfile && <TeamIdentityCard team={ownTeam} role="Your team" />}
            {opponentProfile && <TeamIdentityCard team={opponentTeam} role="Opponent" />}
          </div>
        )}

        <div className="mt-4 border-t border-gray-700 pt-3">
          <h3 className="text-sm font-bold text-white">Observed this game</h3>
          {observed.length > 0 ? (
            <ul className="mt-1 space-y-1 text-xs text-cyan-200">
              {observed.map((line, index) => <li key={`observed-${index}`}>{line}</li>)}
            </ul>
          ) : (
            <p className="mt-1 text-xs text-gray-400">No observed sample yet. Play a few snaps to build one.</p>
          )}
        </div>

        {suggestions.length > 0 && (
          <section className="mt-4 border-t border-gray-700 pt-3" aria-label="Chart-only play suggestions">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <h3 className="text-sm font-bold text-white">Chart-only play suggestions</h3>
                <div className="text-xs text-gray-400">
                  Numeric chart estimates, not conversion odds against a defense.
                </div>
              </div>
              <div className="text-[11px] text-gray-500">
                Excluded: penalties, turnovers, breakaways, symbolic results, and missing rows.
              </div>
            </div>
            <ol className="mt-2 space-y-1">
              {suggestions.map((suggestion, index) => (
                <li
                  key={suggestion.key || suggestion.play || index}
                  className="flex flex-wrap items-center gap-x-3 gap-y-0.5 rounded bg-gray-800/70 px-2 py-1"
                >
                  <span className="text-xs font-bold text-gray-400">{index + 1}.</span>
                  <span className="font-semibold text-white">
                    {suggestion.label}
                    <span className="ml-1 text-xs font-normal text-gray-400">({suggestion.key})</span>
                  </span>
                  <span className="text-xs text-gray-300">
                    target {suggestion.target_yards} yd: {rateText(suggestion.target_rate)}%
                  </span>
                  <span className="text-xs text-gray-300">
                    {rateText(suggestion.success_rate)}% positive gain
                  </span>
                  <span className="text-xs text-gray-300">
                    {Number(suggestion.avg_yards || 0).toFixed(1)} avg yd
                  </span>
                  <span className="text-xs text-gray-300">
                    {rateText(Number(suggestion.coverage || 0) * 100)}% coverage
                  </span>
                  {suggestion.explanation && (
                    <span className="w-full text-[11px] text-gray-400">{suggestion.explanation}</span>
                  )}
                </li>
              ))}
            </ol>
          </section>
        )}

        <div className="mt-4 border-t border-gray-700 pt-3">
          <h3 className="text-sm font-bold text-white">Definitions</h3>
          <dl className="mt-1 grid gap-2 sm:grid-cols-2">
            {DEFINITIONS.map(([term, description]) => (
              <div key={term} className="rounded bg-gray-800/70 p-2">
                <dt className="text-xs font-semibold text-gray-100">{term}</dt>
                <dd className="mt-0.5 text-[11px] text-gray-400">{description}</dd>
              </div>
            ))}
          </dl>
        </div>
      </aside>
    </div>
  );
}
