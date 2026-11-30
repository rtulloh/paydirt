import React from 'react';

function formatPeriodLength(minutes) {
  return Number.isInteger(minutes) ? `${minutes}` : `${minutes}`;
}

function formatOvertimeRules(rules, rulesSeason) {
  if (!rules) return [];
  const period = `${formatPeriodLength(rules.period_length_minutes)}-minute overtime period`;
  const lines = [`${rulesSeason ? `${rulesSeason} rules` : 'Overtime rules'} · ${period}`];
  if (rules.format === 'sudden_death') {
    lines.push('Sudden death: the first score wins.');
  } else {
    lines.push(
      'Modified sudden death: a first-possession touchdown wins; a first-possession field goal lets the other team answer.',
    );
  }
  if (rules.can_end_in_tie_regular && !rules.is_playoff) {
    lines.push('If the overtime period ends tied, the game is a tie.');
  } else {
    lines.push('Overtime continues until there is a winner.');
  }
  return lines;
}

export default function OvertimeAnnouncement({
  homeTeam,
  awayTeam,
  rules = null,
  rulesSeason = null,
  toss = null,
  humanIsHome = true,
  onCall,
  onChoice,
  onContinue,
}) {
  const ruleLines = formatOvertimeRules(rules, rulesSeason);
  const playerWonToss = toss?.playerWonToss === true;
  const choiceRequired = toss?.choiceRequired === true;
  // When the human loses the toss the CPU receives; name the CPU's edition.
  const cpuTeam = humanIsHome ? awayTeam : homeTeam;
  const opponent = cpuTeam?.short_name || 'The opponent';

  return (
    <div className="board-panel p-6 text-center" data-testid="overtime-announcement">
      <h2 className="text-3xl font-heading font-bold mb-2 text-gray-800">OVERTIME</h2>
      <div className="text-base text-gray-600 mb-4">End of regulation — the game is tied</div>
      <div className="text-lg font-bold text-gray-800 mb-4">
        {awayTeam?.short_name || 'AWAY'} {awayTeam?.name || 'Away'} at{' '}
        {homeTeam?.short_name || 'HOME'} {homeTeam?.name || 'Home'}
      </div>

      <div
        className="mx-auto mb-5 max-w-xl rounded-lg bg-gray-100 px-4 py-3 text-left text-sm text-gray-700"
        data-testid="overtime-rules"
      >
        {ruleLines.map(line => <p key={line} className="mb-1 last:mb-0">{line}</p>)}
      </div>

      {!toss && (
        <>
          <p className="text-lg text-gray-700 mb-3">Call the overtime coin toss:</p>
          <div className="flex justify-center gap-4">
            <button
              type="button"
              onClick={() => onCall?.('heads')}
              className="play-button text-base px-8 py-3 bg-green-600 hover:bg-green-700"
              data-testid="ot-choose-heads"
            >
              HEADS
            </button>
            <button
              type="button"
              onClick={() => onCall?.('tails')}
              className="play-button text-base px-8 py-3 bg-blue-600 hover:bg-blue-700"
              data-testid="ot-choose-tails"
            >
              TAILS
            </button>
          </div>
        </>
      )}

      {toss && (
        <div className="animate-fade-in">
          <p className="text-lg text-gray-700 mb-2 capitalize">It&apos;s {toss.coinResult}!</p>
          <p className={`text-base mb-4 font-bold ${playerWonToss ? 'text-green-600' : 'text-red-600'}`}>
            {playerWonToss ? 'You won the toss!' : 'You lost the toss'}
          </p>
          {choiceRequired ? (
            <>
              <p className="text-base text-gray-700 mb-2">Choose what to do:</p>
              <div className="flex justify-center gap-4">
                <button
                  type="button"
                  onClick={() => onChoice?.('receive')}
                  className="play-button text-base px-6 py-3 bg-green-600 hover:bg-green-700"
                  data-testid="ot-choose-receive"
                >
                  RECEIVE
                </button>
                <button
                  type="button"
                  onClick={() => onChoice?.('kick')}
                  className="play-button text-base px-6 py-3 bg-blue-600 hover:bg-blue-700"
                  data-testid="ot-choose-kick"
                >
                  KICK OFF
                </button>
              </div>
            </>
          ) : (
            <>
              <p className="text-base text-gray-600 mb-3">{opponent} elects to receive.</p>
              <button
                type="button"
                onClick={() => onContinue?.()}
                className="play-button text-base px-6 py-3"
                data-testid="overtime-continue"
              >
                CONTINUE
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
