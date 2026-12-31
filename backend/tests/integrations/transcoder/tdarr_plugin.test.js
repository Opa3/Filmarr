'use strict';
/*
 * Filmarr's Tdarr plugin: what it decides from the ffprobe data, and how it picks the way to
 * convert. No ffmpeg needed. Run: node --test backend/tests/integrations/transcoder/*.test.js
 */

const assert = require('node:assert/strict');
const path = require('node:path');
const { test } = require('node:test');

const { plan, pipelines, plugin } = require(
  path.join(__dirname, '../../../src/filmarr/integrations/transcoder/tdarr_plugin.js'),
);

const video = (extra = {}) => ({ index: 0, codec_type: 'video', codec_name: 'hevc', width: 3840, height: 2160, ...extra });
const audio = (extra = {}) => ({ index: 1, codec_type: 'audio', codec_name: 'eac3', channels: 6, ...extra });
const subtitle = (codec) => ({ index: 2, codec_type: 'subtitle', codec_name: codec });
const file = (streams, container = 'mkv') => ({
  container,
  file: `/data/movies/Film/Film.${container}`,
  ffProbeData: { streams },
});
const hdr = { color_transfer: 'smpte2084' };
const ids = (target) => pipelines(target).map((p) => p.id);

test('a file at the target, or only just above it, is left alone', () => {
  for (const size of [{ width: 1920, height: 1080 }, { width: 1998, height: 1088 }]) {
    assert.deepEqual(plan(file([video(size)])), { done: true });
  }
  assert.equal(plan(file([video({ width: 2560, height: 1440 })])).height, 1080);
  assert.equal(plan(file([video({ width: 1920, height: 1080 })]), { target: '720' }).height, 720);
});

test('a bigger picture is scaled to fit, with even sides', () => {
  const found = plan(file([video({ width: 3840, height: 1600 }), audio()]));
  assert.deepEqual([found.width, found.height, found.codec, found.container], [1920, 800, 'h264', 'mkv']);
});

test('without a video there is nothing to do', () => {
  assert.deepEqual(plan(file([audio()])), { skip: 'no_video' });
  assert.deepEqual(plan(file([video({ disposition: { attached_pic: 1 } })])), { skip: 'no_video' });
});

test('Dolby Vision without an HDR10 base is left alone', () => {
  const dovi = (compatibility) => ({
    side_data_list: [{ side_data_type: 'DOVI configuration record', dv_bl_signal_compatibility_id: compatibility }],
  });
  assert.deepEqual(plan(file([video(dovi(0))])), { skip: 'dolby_vision' });
  assert.equal(plan(file([video({ ...dovi(1), ...hdr })])).hdr, true);
});

test('HDR stays only for H.265 and only when asked for', () => {
  const source = file([video(hdr)]);
  assert.equal(plan(source, { video: 'h265', keep_hdr: 'true' }).keepHdr, true);
  assert.equal(plan(source, { video: 'h265' }).keepHdr, false);
  assert.equal(plan(source, { video: 'h264', keep_hdr: 'true' }).keepHdr, false);
});

test('MP4 takes text subtitles; image and styled ones keep the file MKV', () => {
  const to = (codec) => plan(file([video(), audio(), subtitle(codec)]), { container: 'mp4' });
  const text = to('subrip');
  assert.equal(text.container, 'mp4');
  assert.ok(text.streamArgs.includes('-c:s:0 mov_text'));
  for (const codec of ['hdmv_pgs_subtitle', 'ass']) {
    assert.equal(to(codec).container, 'mkv', codec);
  }
});

test('subtitles no container holds are left out, the rest is kept', () => {
  const found = plan(file([video(), audio(), subtitle('dvb_teletext'), subtitle('subrip')]));
  assert.equal(found.dropped, 1);
  assert.deepEqual(
    found.maps.filter((m) => m.includes(':s:')),
    ['-map 0:s:1'],
  );
});

test('more than 5.1 becomes 5.1 AAC, AAC up to 5.1 and "copy" are left', () => {
  const args = (stream, inputs) => plan(file([video(), stream]), inputs).streamArgs.join(' ');
  const surround = args(audio({ channels: 8 }));
  assert.match(surround, /-c:a:0 aac -b:a:0 448k -filter:a:0 aformat=channel_layouts=5\.1/);
  assert.doesNotMatch(args(audio({ codec_name: 'aac', channels: 6 })), /-c:a/);
  assert.doesNotMatch(args(audio({ channels: 8 }), { audio: 'copy' }), /-c:a/);
});

test('the graphics unit comes first, the processor last', () => {
  assert.deepEqual(ids(plan(file([video()]))), ['qsv', 'vaapi', 'nvenc', 'cpu+qsv', 'cpu+vaapi', 'cpu+nvenc', 'cpu']);
  // HLG is not tone mapped by the graphics units.
  assert.equal(ids(plan(file([video({ color_transfer: 'arib-std-b67' })])))[0], 'cpu+qsv');
});

test('the plugin takes the first way that works on the file', () => {
  // Only the pure software way works here.
  const software = (_ffmpeg, args) => {
    if (!args.includes('libx264') || args.includes('-hwaccel')) throw new Error('no device');
  };
  const answer = plugin(file([video(), audio()]), {}, {}, { ffmpegPath: 'ffmpeg' }, software);
  assert.equal(answer.processFile, true);
  assert.equal(answer.container, '.mkv');
  assert.match(answer.preset, /<io>.*-c:v libx264/);
  assert.match(answer.infoLog, /FILMARR \{"result":"convert","pipeline":"cpu","encoder":"libx264"/);
});

test('when no way works the file is left, and the report says why', () => {
  const broken = () => {
    throw new Error('no device');
  };
  const answer = plugin(file([video(), audio()]), {}, {}, {}, broken);
  assert.equal(answer.processFile, false);
  assert.match(answer.infoLog, /FILMARR \{"result":"skip","reason":"no_encoder"\}/);
});
