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
  const topSuggestion = mode === 'full' && side === 'offense' ? suggestions[0] || null : null;

  return (
    <section
      className="mx-4 mb-2 rounded-lg border border-amber-500/60 bg-gray-800 px-3 py-2 text-xs text-gray-200 shadow-lg"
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
          <span className="text-[10px] text-gray-500">Shown once at change of possession</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {onOpenScouting && (
            <button
              type="button"
              onClick={onOpenScouting}
              title="Open full coaching and scouting details"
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
              disabled={busy}
              className="rounded border border-gray-600 px-2 py-1 text-xs text-gray-200 hover:border-amber-400"
            >
              Hide panel
            </button>
          )}
        </div>
      </div>

      {(ownLines.length > 0 || opponentLines.length > 0) && (
        <div className={`mt-1.5 grid gap-x-4 gap-y-1 ${ownLines.length > 0 && opponentLines.length > 0 ? 'md:grid-cols-2' : ''}`}>
          {ownLines.length > 0 && (
            <div className="min-w-0">
              <div className="text-[10px] font-semibold uppercase tracking-wide text-amber-300/80">Your team</div>
              <p className="truncate text-gray-200" title={ownLines.join(' ')}>
                <span className="font-semibold text-white">{ownLines[0]}</span>
                {ownLines[1] && <span className="text-gray-400"> {ownLines[1]}</span>}
              </p>
            </div>
          )}
          {opponentLines.length > 0 && (
            <div className="min-w-0">
              <div className="text-[10px] font-semibold uppercase tracking-wide text-amber-300/80">Opponent</div>
              <p className="truncate text-gray-200" title={opponentLines.join(' ')}>
                <span className="font-semibold text-white">{opponentLines[0]}</span>
                {opponentLines[1] && <span className="text-gray-400"> {opponentLines[1]}</span>}
              </p>
            </div>
          )}
        </div>
      )}

      {(observedLines.length > 0 || clockTip || topSuggestion) && (
        <div className="mt-1.5 flex flex-wrap items-baseline gap-x-3 gap-y-0.5 border-t border-gray-700 pt-1.5">
          {observedLines.length > 0 && (
            <span className="max-w-full truncate text-cyan-200" title={observedLines.join(' ')}>
              Observed: {observedLines.join(' ')}
            </span>
          )}
          {clockTip && (
            <span className="text-amber-200"><strong>Clock:</strong> {clockTip}</span>
          )}
          {topSuggestion && (
            <span className="text-gray-300">
              Top chart suggestion: <strong className="text-white">{topSuggestion.label}</strong> ({topSuggestion.key}) · target {topSuggestion.target_yards} yd: {rateText(topSuggestion.target_rate)}%
            </span>
          )}
        </div>
      )}
    </section>
  );
}
