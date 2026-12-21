import React from 'react';

const MODE_LABELS = { off: 'Off', hints: 'Hints', full: 'Full' };
const SIDE_TITLES = { offense: 'Your offense', defense: 'Your defense' };

const asList = (value) => (Array.isArray(value) ? value : []);
const rateText = (value) => Math.round(Number(value) || 0);

export default function CoachBriefing({
  briefing,
  coachAssist = 'hints',
  busy = false,
  onClose,
  onModeChange,
  onOpenScouting,
}) {
  if (!briefing) return null;
  const mode = briefing.mode || coachAssist;
  const side = briefing.side === 'defense' ? 'defense' : 'offense';
  const ownLines = asList(briefing.own_lines);
  const opponentLines = asList(briefing.opponent_lines);
  const observedLines = asList(briefing.observed_lines);
  const suggestions = asList(briefing.suggestions);
  const clockTip = briefing.clock_tip || '';

  return (
    <section
      className="mx-4 mb-3 rounded-lg border border-amber-500/60 bg-gray-800 p-3 text-sm text-gray-200 shadow-lg"
      aria-label="Coach Assist briefing"
      data-testid="coach-briefing"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-bold uppercase tracking-wider text-amber-300">Coach Assist</span>
          <span className="font-bold text-white">{SIDE_TITLES[side]}</span>
          <span className="rounded bg-amber-500/20 px-2 py-0.5 text-xs font-semibold text-amber-200">
            {MODE_LABELS[mode] || mode}
          </span>
          <span className="text-xs text-gray-400">Shown once at change of possession</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {onOpenScouting && (
            <button
              type="button"
              onClick={onOpenScouting}
              className="rounded border border-gray-600 px-2 py-1 text-xs text-gray-200 hover:border-amber-400"
            >
              Scouting details
            </button>
          )}
          {onModeChange && (
            <div className="flex gap-1" role="group" aria-label="Coach Assist mode">
              {['off', 'hints', 'full'].map((value) => (
                <button
                  key={value}
                  type="button"
                  disabled={busy}
                  aria-pressed={coachAssist === value}
                  onClick={() => onModeChange(value)}
                  className={`rounded px-2 py-1 text-xs font-semibold ${
                    coachAssist === value
                      ? 'bg-amber-500 text-gray-950'
                      : 'border border-gray-600 text-gray-300 hover:border-amber-400'
                  }`}
                >
                  {MODE_LABELS[value]}
                </button>
              ))}
            </div>
          )}
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              className="rounded border border-gray-600 px-2 py-1 text-xs text-gray-200 hover:border-amber-400"
            >
              Hide panel
            </button>
          )}
        </div>
      </div>

      {(ownLines.length > 0 || opponentLines.length > 0) && (
        <div className={`mt-3 grid gap-3 ${ownLines.length > 0 && opponentLines.length > 0 ? 'md:grid-cols-2' : ''}`}>
          {ownLines.length > 0 && (
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-wide text-amber-300/80">Your team</div>
              {ownLines.map((line, index) => (
                <p key={`own-${index}`} className="mt-0.5 text-gray-200">{line}</p>
              ))}
            </div>
          )}
          {opponentLines.length > 0 && (
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-wide text-amber-300/80">Opponent</div>
              {opponentLines.map((line, index) => (
                <p key={`opp-${index}`} className="mt-0.5 text-gray-200">{line}</p>
              ))}
            </div>
          )}
        </div>
      )}

      {(observedLines.length > 0 || clockTip) && (
        <div className="mt-2 space-y-1 border-t border-gray-700 pt-2">
          {observedLines.map((line, index) => (
            <p key={`obs-${index}`} className="text-cyan-200">{line}</p>
          ))}
          {clockTip && (
            <p className="text-amber-200"><strong>Clock:</strong> {clockTip}</p>
          )}
        </div>
      )}

      {mode === 'full' && side === 'offense' && suggestions.length > 0 && (
        <div className="mt-3 border-t border-gray-700 pt-2" data-testid="coach-suggestions">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <div className="font-bold text-white">Chart-only play suggestions</div>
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
                className="flex flex-wrap items-center gap-x-3 gap-y-0.5 rounded bg-gray-900/60 px-2 py-1"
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
        </div>
      )}
    </section>
  );
}
