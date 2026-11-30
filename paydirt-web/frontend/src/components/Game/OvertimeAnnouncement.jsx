import React from 'react';

export default function OvertimeAnnouncement({ homeTeam, awayTeam, onContinue }) {
  return (
    <div className="board-panel p-6 text-center" data-testid="overtime-announcement">
      <h2 className="text-3xl font-heading font-bold mb-2 text-gray-800">OVERTIME</h2>
      <div className="text-base text-gray-600 mb-4">End of regulation — the game is tied</div>
      <div className="text-lg font-bold text-gray-800 mb-4">
        {awayTeam?.short_name || 'AWAY'} {awayTeam?.name || 'Away'} at{' '}
        {homeTeam?.short_name || 'HOME'} {homeTeam?.name || 'Home'}
      </div>
      <p className="text-sm text-gray-600 mb-5">
        Overtime rules apply. The coin-toss winner receives the opening kickoff.
      </p>
      <button type="button" onClick={onContinue} className="play-button text-base px-6 py-3" data-testid="overtime-continue">
        START OVERTIME
      </button>
    </div>
  );
}
