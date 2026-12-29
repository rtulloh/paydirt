export function matchingSavedGame(records, campaignId, fixture) {
  if (!fixture?.game_id) return null;
  return records.find(record => record.metadata?.campaignId === campaignId
    && record.metadata?.fixtureId === fixture.id
    && record.metadata?.gameId === fixture.game_id) || null;
}

export function standaloneMetadata(metadata) {
  const standalone = { ...(metadata || {}) };
  delete standalone.campaignId;
  delete standalone.fixtureId;
  return standalone;
}

export function campaignSaveState(record, campaignRecord) {
  if (!record?.metadata?.campaignId) return { kind: 'exhibition' };
  const fixture = campaignRecord?.campaign?.fixtures?.find(item => item.id === record.metadata.fixtureId);
  if (!fixture || fixture.game_id !== record.metadata.gameId
      || !['in_progress', 'completed'].includes(fixture.status)) return { kind: 'orphaned' };
  return { kind: 'linked', fixture };
}
