import { beforeEach, describe, expect, it } from 'vitest';
import { handednessFromSimPlayers, useSystemStore } from './useSystemStore';
import type { SimPlayer } from '../types/socket';

const player = (target: string, handed: SimPlayer['handed'], club = 'driver'): SimPlayer => ({
  target,
  handed,
  club,
});

describe('useSystemStore sim player reports', () => {
  beforeEach(() => {
    useSystemStore.setState({ simPlayers: {} });
  });

  it('starts with no player reports', () => {
    expect(useSystemStore.getState().simPlayers).toEqual({});
  });

  it('keys player updates by target', () => {
    useSystemStore.getState().setSimPlayer(player('gspro', 'LH'));
    useSystemStore.getState().setSimPlayer(player('gspro', 'RH', 'iron_7'));

    const players = useSystemStore.getState().simPlayers;
    expect(Object.keys(players)).toEqual(['gspro']);
    expect(players.gspro).toEqual(player('gspro', 'RH', 'iron_7'));
  });

  it('keeps separate targets separate', () => {
    useSystemStore.getState().setSimPlayer(player('gspro', 'LH'));
    useSystemStore.getState().setSimPlayer(player('opengolfsim', 'RH'));

    const players = useSystemStore.getState().simPlayers;
    expect(players.gspro.handed).toBe('LH');
    expect(players.opengolfsim.handed).toBe('RH');
  });
});

describe('handednessFromSimPlayers', () => {
  it('is null while no sim has reported', () => {
    expect(handednessFromSimPlayers({})).toBeNull();
  });

  it('prefers LH when any sim reports a left-handed player', () => {
    const players = { gspro: player('gspro', 'RH'), opengolfsim: player('opengolfsim', 'LH') };

    expect(handednessFromSimPlayers(players)).toBe('LH');
  });

  it('is RH when every report is right-handed', () => {
    const players = { gspro: player('gspro', 'RH'), opengolfsim: player('opengolfsim', 'RH') };

    expect(handednessFromSimPlayers(players)).toBe('RH');
  });

  it('ignores reports whose handedness is unknown', () => {
    expect(handednessFromSimPlayers({ gspro: player('gspro', null) })).toBeNull();
  });
});
