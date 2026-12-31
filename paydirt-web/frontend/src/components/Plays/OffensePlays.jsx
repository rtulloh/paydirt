import { useEffect, useCallback } from 'react'

const OFFENSIVE_PLAYS = {
  RUNS: [
    { key: '1', name: 'Ln-Plg' },
    { key: '2', name: 'O-Tkl' },
    { key: '3', name: 'End-Rn' },
    { key: '4', name: 'Draw' },
  ],
  PASSES: [
    { key: '5', name: 'Screen' },
    { key: '6', name: 'Shrt' },
    { key: '7', name: 'Med' },
    { key: '8', name: 'Long' },
    { key: '9', name: 'TE/SL' },
  ],
  SPECIAL: [
    { key: 'Q', name: 'Sneak' },
    { key: 'K', name: 'Kneel' },
    { key: 'P', name: 'Punt' },
    { key: 'F', name: 'FG' },
  ],
}

const COACH_RANK_STYLES = {
  1: {
    ring: 'ring-2 ring-amber-400',
    badge: 'bg-amber-400/20 text-amber-300',
  },
  2: {
    ring: 'ring-2 ring-sky-400',
    badge: 'bg-sky-400/20 text-sky-300',
  },
  3: {
    ring: 'ring-2 ring-violet-400',
    badge: 'bg-violet-400/20 text-violet-300',
  },
}

const formatTargetRate = (suggestion) => {
  const rate = Number(suggestion?.target_rate)
  return Number.isFinite(rate) ? `${Math.round(rate)}%` : ''
}

export function OffensePlays({
  selectedPlay,
  onSelectPlay,
  defaultPlay = null,
  coachSuggestions = [],
  disabled = false,
  isHumanTurn = true,
}) {
  const handleKeyPress = useCallback((event) => {
    // Ignore if disabled, not human's turn, or modifier keys are pressed (Ctrl/Cmd for shortcuts)
    if (disabled || !isHumanTurn || event.ctrlKey || event.metaKey || event.altKey) return
    const editableAttribute = event.target?.getAttribute?.('contenteditable')
    if ((event.target?.tagName === 'INPUT' && event.target.type !== 'checkbox')
        || event.target?.tagName === 'TEXTAREA' || event.target?.tagName === 'SELECT'
        || event.target?.isContentEditable
        || (editableAttribute != null && editableAttribute.toLowerCase() !== 'false')) return
    const key = event.key.toUpperCase()
    const allPlays = [...OFFENSIVE_PLAYS.RUNS, ...OFFENSIVE_PLAYS.PASSES, ...OFFENSIVE_PLAYS.SPECIAL]
    const play = allPlays.find(p => p.key === key)
    if (play) onSelectPlay(key)
  }, [disabled, isHumanTurn, onSelectPlay])

  useEffect(() => {
    window.addEventListener('keydown', handleKeyPress)
    return () => window.removeEventListener('keydown', handleKeyPress)
  }, [handleKeyPress])

  const suggestionByKey = new Map(
    (Array.isArray(coachSuggestions) ? coachSuggestions : [])
      .filter(suggestion => suggestion?.key != null)
      .slice(0, 3)
      .map((suggestion, index) => [
        String(suggestion.key).toUpperCase(),
        { ...suggestion, rank: index + 1 },
      ]),
  )

  const renderPlayButton = (play) => {
    const isSelected = selectedPlay === play.key
    const isDefault = defaultPlay === play.key
    const suggestion = suggestionByKey.get(play.key)
    const suggestionRank = suggestion?.rank
    const rankStyle = suggestionRank ? COACH_RANK_STYLES[suggestionRank] : null
    const targetRate = formatTargetRate(suggestion)
    const badgeText = isDefault
      ? `Default${targetRate ? ` · ${targetRate}` : ''}`
      : suggestion
        ? `Coach ${suggestionRank}${targetRate ? ` · ${targetRate}` : ''}`
        : null
    const badgeStyle = rankStyle?.badge || COACH_RANK_STYLES[1].badge
    const ringClass = isSelected
      ? 'ring-2 ring-yellow-400 bg-gray-600'
      : isDefault
        ? COACH_RANK_STYLES[1].ring
        : rankStyle?.ring || ''
    const title = suggestion
      ? [suggestion.explanation, `Coach suggestion ${suggestionRank}`].filter(Boolean).join(' · ')
      : undefined
    return (
      <button
        key={play.key}
        onClick={() => onSelectPlay(play.key)}
        disabled={disabled || !isHumanTurn}
        title={title}
        className={`
          bg-gray-700 hover:bg-gray-600 disabled:bg-gray-800 disabled:cursor-not-allowed
          rounded-lg p-3 flex flex-col items-center justify-center transition-colors
          ${ringClass}
        `}
        data-testid={`offense-play-${play.key.toLowerCase()}`}
        data-default={isDefault ? 'true' : undefined}
        data-coach-rank={suggestionRank}
      >
        <span className="text-lg font-bold text-white">{play.key}</span>
        <span className="text-xs text-gray-400">{play.name}</span>
        {badgeText && (
          <span
            aria-hidden="true"
            data-testid={isDefault
              ? `offense-default-${play.key.toLowerCase()}`
              : `offense-coach-${play.key.toLowerCase()}`}
            className={`mt-0.5 rounded px-1 text-[8px] font-bold uppercase tracking-wide whitespace-nowrap ${badgeStyle}`}
          >
            {badgeText}
          </span>
        )}
      </button>
    )
  }

  if (!isHumanTurn) {
    return (
      <div className="bg-gray-800 rounded-lg p-4 text-center" data-testid="offense-plays">
        <div className="text-gray-500">CPU selecting...</div>
      </div>
    )
  }

  return (
    <div className="bg-gray-800 rounded-lg p-4" data-testid="offense-plays">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1">
        <div className="text-sm text-gray-400 font-medium">YOUR PLAY</div>
        {suggestionByKey.size > 0 && (
          <div
            data-testid="coach-play-legend"
            className="text-[10px] font-semibold uppercase tracking-wide text-cyan-300/80"
          >
            Coach top {suggestionByKey.size} · target %
          </div>
        )}
      </div>
      
      <div className="mb-3">
        <div className="text-[10px] text-gray-600 mb-1 uppercase">RUNS</div>
        <div className="grid grid-cols-4 gap-2">
          {OFFENSIVE_PLAYS.RUNS.map(renderPlayButton)}
        </div>
      </div>

      <div className="mb-3">
        <div className="text-[10px] text-gray-600 mb-1 uppercase">PASSES</div>
        <div className="grid grid-cols-5 gap-1">
          {OFFENSIVE_PLAYS.PASSES.map(renderPlayButton)}
        </div>
      </div>

      <div>
        <div className="text-[10px] text-gray-600 mb-1 uppercase">SPECIAL</div>
        <div className="grid grid-cols-5 gap-1">
          {OFFENSIVE_PLAYS.SPECIAL.map(renderPlayButton)}
        </div>
      </div>
    </div>
  )
}

export default OffensePlays
