import { useState } from 'react'
import PlayLogDisplay from './PlayLogDisplay'

const BOX_FIELDS = [
  ['first_downs', 'First downs'],
  ['total_yards', 'Total yards'],
  ['rushing_yards', 'Rushing yards'],
  ['net_passing_yards', 'Net passing yards'],
  ['passing_yards', 'Gross passing yards'],
  ['turnovers', 'Turnovers'],
  ['interceptions_thrown', 'Interceptions thrown'],
  ['fumbles_lost', 'Fumbles lost'],
  ['penalties', 'Penalties'],
  ['penalty_yards', 'Penalty yards'],
  ['sacks', 'Sacks allowed'],
  ['sack_yards', 'Sack yards lost'],
]

function teamLabel(team, fallback) {
  const name = team?.short_name || team?.name || fallback
  const season = team?.season ? ` '${String(team.season).slice(-2)}` : ''
  return `${name}${season}`
}

function statValue(stats, key) {
  const value = stats?.[key]
  return value !== null && value !== undefined ? String(value) : '—'
}

export function GameOver({
  homeTeam,
  awayTeam,
  homeScore,
  awayScore,
  homeStats,
  awayStats,
  playLog = [],
  onNewGame,
}) {
  const [showPlayLog, setShowPlayLog] = useState(false)
  const isHomeWinner = homeScore > awayScore
  const isAwayWinner = awayScore > homeScore
  const isTie = homeScore === awayScore

  const winner = isHomeWinner ? homeTeam : isAwayWinner ? awayTeam : null
  const boxFields = BOX_FIELDS.filter(
    ([key]) => statValue(homeStats, key) !== '—' || statValue(awayStats, key) !== '—'
  )
  const hasBoxScore = boxFields.length > 0

  return (
    <div className="board-panel p-6 text-center" data-testid="game-over">
      <h2 className="text-3xl font-heading font-bold mb-4 text-gray-800">
        GAME OVER
      </h2>

      <div className="mb-6">
        <div className="flex justify-center items-center gap-6 mb-4">
          <div className="text-center">
            <div
              className="w-16 h-16 mx-auto mb-2 rounded-full flex items-center justify-center text-white text-lg font-bold"
              style={{ backgroundColor: homeTeam?.team_color || '#666' }}
              data-testid="home-team-icon"
            >
              {homeTeam?.short_name?.slice(0, 2) || 'HM'}
            </div>
            <div className="text-base font-bold text-gray-800">
              {homeTeam?.name || 'Home Team'}
            </div>
            <div
              className={`text-3xl font-bold mt-1 ${isHomeWinner ? 'text-green-600' : 'text-gray-600'}`}
              data-testid="home-score"
            >
              {homeScore}
            </div>
          </div>

          <div className="text-2xl text-gray-400 font-bold">vs</div>

          <div className="text-center">
            <div
              className="w-16 h-16 mx-auto mb-2 rounded-full flex items-center justify-center text-white text-lg font-bold"
              style={{ backgroundColor: awayTeam?.team_color || '#666' }}
              data-testid="away-team-icon"
            >
              {awayTeam?.short_name?.slice(0, 2) || 'AW'}
            </div>
            <div className="text-base font-bold text-gray-800">
              {awayTeam?.name || 'Away Team'}
            </div>
            <div
              className={`text-3xl font-bold mt-1 ${isAwayWinner ? 'text-green-600' : 'text-gray-600'}`}
              data-testid="away-score"
            >
              {awayScore}
            </div>
          </div>
        </div>

        {winner && (
          <div className="text-xl font-bold text-yellow-600 mb-2 animate-pulse">
            {winner.name} WINS!
          </div>
        )}

        {isTie && (
          <div className="text-xl font-bold text-gray-500 mb-2">
            IT'S A TIE!
          </div>
        )}
      </div>

      <section className="mb-6" aria-label="Final box score">
        <h3 className="text-lg font-heading font-bold mb-2 text-gray-800">
          FINAL BOX SCORE
        </h3>
        {hasBoxScore ? (
          <div className="overflow-x-auto">
            <table className="mx-auto text-sm text-gray-800" data-testid="game-over-box-score">
              <thead>
                <tr className="border-b border-gray-300">
                  <th scope="col" className="px-3 py-1 text-left">Statistic</th>
                  <th scope="col" className="px-3 py-1 text-right">{teamLabel(awayTeam, 'Away')}</th>
                  <th scope="col" className="px-3 py-1 text-right">{teamLabel(homeTeam, 'Home')}</th>
                </tr>
              </thead>
              <tbody>
                {boxFields.map(([key, label]) => {
                  const testKey = key.replace(/_/g, '-')
                  return (
                    <tr key={key} className="border-b border-gray-200/60">
                      <th scope="row" className="px-3 py-1 text-left font-normal">{label}</th>
                      <td className="px-3 py-1 text-right tabular-nums" data-testid={`away-${testKey}`}>
                        {statValue(awayStats, key)}
                      </td>
                      <td className="px-3 py-1 text-right tabular-nums" data-testid={`home-${testKey}`}>
                        {statValue(homeStats, key)}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-sm text-gray-500" data-testid="box-score-unavailable">
            Box score unavailable for this game.
          </p>
        )}
      </section>

      {showPlayLog && (
        <section
          className="mb-6 text-left bg-gray-900 rounded p-3"
          data-testid="game-over-play-log"
          aria-label="Play log"
        >
          <PlayLogDisplay plays={playLog} showHeading={true} />
        </section>
      )}

      <div className="flex justify-center gap-4 flex-wrap">
        <button
          type="button"
          onClick={() => setShowPlayLog((visible) => !visible)}
          className="play-button text-base px-6 py-3"
          data-testid="toggle-play-log"
          aria-expanded={showPlayLog}
        >
          {showPlayLog ? 'HIDE PLAY LOG' : 'SHOW PLAY LOG'}
        </button>
        <button
          type="button"
          onClick={onNewGame}
          className="play-button text-base px-6 py-3"
          data-testid="new-game-button"
        >
          NEW GAME
        </button>
      </div>
    </div>
  )
}

export default GameOver
