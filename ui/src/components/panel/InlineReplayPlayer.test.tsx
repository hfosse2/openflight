import { renderToString } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { CameraReplay } from '../../types/shot';
import { InlineReplayPlayer } from './InlineReplayPlayer';

const replay: CameraReplay = {
  id: 'replay-123',
  frame_count: 99,
  trigger_frame: 73,
  playback_fps: 60,
  duration_seconds: 1.65,
  display_mirror_horizontal: false,
};

const readyState = { kind: 'ready', videoUrl: 'http://localhost/replay.mp4' } as const;

describe('InlineReplayPlayer', () => {
  it('shows the preparation state before the MP4 is ready', () => {
    const html = renderToString(
      <InlineReplayPlayer replay={replay} state={{ kind: 'preparing' }} onRetry={() => {}} />
    );

    expect(html).toContain('role="status"');
    expect(html).toContain('Preparing replay');
    expect(html).not.toContain('<video');
  });

  it('offers retry after preparation fails', () => {
    const html = renderToString(
      <InlineReplayPlayer replay={replay} state={{ kind: 'error' }} onRetry={() => {}} />
    );

    expect(html).toContain('role="alert"');
    expect(html).toContain('Could not prepare replay');
    expect(html).toContain('Try again');
  });

  it('gives playback failures their own retryable feedback', () => {
    const html = renderToString(
      <InlineReplayPlayer
        replay={replay}
        state={{ kind: 'error', stage: 'playback' }}
        onRetry={() => {}}
      />
    );

    expect(html).toContain('Could not play replay');
    expect(html).toContain('Try again');
  });

  it('renders a natively controlled, autoplaying video when ready', () => {
    const html = renderToString(
      <InlineReplayPlayer replay={replay} state={readyState} onRetry={() => {}} />
    );

    expect(html).toContain('src="http://localhost/replay.mp4"');
    expect(html).toContain('controls=""');
    expect(html).toContain('autoPlay=""');
    expect(html).toContain('muted=""');
    expect(html).toContain('playsInline=""');
    expect(html).toContain('aria-label="Strike replay"');
  });

  it('mirrors only captures that request an operator-facing correction', () => {
    const mirrored = renderToString(
      <InlineReplayPlayer
        replay={{ ...replay, display_mirror_horizontal: true }}
        state={readyState}
        onRetry={() => {}}
      />
    );
    const straight = renderToString(
      <InlineReplayPlayer replay={replay} state={readyState} onRetry={() => {}} />
    );

    expect(mirrored).toContain('inline-replay__video--mirrored');
    expect(straight).not.toContain('inline-replay__video--mirrored');
  });
});