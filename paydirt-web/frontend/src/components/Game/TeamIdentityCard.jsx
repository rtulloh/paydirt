import React from 'react';

export default function TeamIdentityCard({ team, role = '', testId = '' }) {
  const profile = team?.tendencies;
  if (!profile) return null;
  const frontLabel = profile.base_front_label || (profile.base_front ? `Base ${profile.base_front}` : '');
  const season = team.season || profile.season;
  return (
    <article
      className="rounded-lg border border-gray-700 bg-gray-900/60 p-3 text-left text-xs text-gray-300"
      data-testid={testId || undefined}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          {role && (
            <div className="text-[10px] font-semibold uppercase tracking-wide text-gray-500">{role}</div>
          )}
          <div className="text-sm font-bold text-white">
            {season ? `${season} ` : ''}{team.name}
          </div>
        </div>
        {frontLabel && (
          <span className="rounded bg-amber-500/20 px-2 py-0.5 text-[11px] font-semibold text-amber-300">
            {frontLabel}
          </span>
        )}
      </div>
      <div className="mt-2 grid gap-3 sm:grid-cols-2">
        <div>
          <div className="text-[10px] font-semibold uppercase tracking-wide text-gray-500">Offense</div>
          <div className="mt-0.5 font-semibold text-gray-100">{profile.offense_summary}</div>
          {profile.offense_coach_note && (
            <p className="mt-1 text-gray-400">{profile.offense_coach_note}</p>
          )}
        </div>
        <div>
          <div className="text-[10px] font-semibold uppercase tracking-wide text-gray-500">Defense</div>
          <div className="mt-0.5 font-semibold text-gray-100">{profile.defense_summary}</div>
          {profile.defense_coach_note && (
            <p className="mt-1 text-gray-400">{profile.defense_coach_note}</p>
          )}
        </div>
      </div>
      {profile.base_front_advice && (
        <p className="mt-2 border-t border-gray-800 pt-2 text-gray-400">{profile.base_front_advice}</p>
      )}
    </article>
  );
}
