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
});

test('HDR is tone mapped by the processor, between decoding and encoding on the graphics unit', () => {
  for (const transfer of ['smpte2084', 'arib-std-b67']) {
    const list = pipelines(plan(file([video({ color_transfer: transfer })])));
    const [qsv, vaapi] = list;
    assert.deepEqual([qsv.id, vaapi.id], ['qsv', 'vaapi'], transfer);
    assert.match(qsv.filter, /^vpp_qsv=w=1920:h=1080:format=p010,hwdownload,format=p010le,tonemapx=/);
    assert.match(vaapi.filter, /^scale_vaapi=w=1920:h=1080:format=p010,hwdownload,format=p010le,tonemapx=.*,hwupload$/);
    assert.equal(qsv.encoder.name, 'h264_qsv');
    // Intel's own tone mapping comes out dark, and vpp_qsv leaves it out without mastering data.
    for (const { filter } of list) assert.doesNotMatch(filter, /vpp_qsv=[^,]*tonemap=|tonemap_vaapi/);
  }
  // NVIDIA tone maps HDR10 well on its own.
  assert.match(pipelines(plan(file([video(hdr)]))).find((p) => p.id === 'nvenc').filter, /tonemap_cuda=/);
});

const sized = (kbps, seconds = 7200) => ({
  ...file([video()]),
  duration: seconds,
  file_size: (kbps * 1000 * seconds) / 8 / 1048576,
});

test('the quality setting chooses a video bit rate, by codec and resolution', () => {
  const kbps = (inputs) => plan(file([video()]), inputs).kbps;
  assert.deepEqual([kbps({ quality: 'high' }), kbps({}), kbps({ quality: 'small' })], [8000, 5000, 3000]);
  assert.equal(kbps({ video: 'h265' }), 3500);
  assert.equal(kbps({ target: '720' }), 3000);
});

test('a source with a low bit rate is not asked for more than a part of it', () => {
  assert.equal(plan(sized(4000)).kbps, 2800);
  assert.equal(plan(sized(40000)).kbps, 5000);
});

test('every way to convert aims for that bit rate, none for a quality number', () => {
  // A quality number gives very different sizes from one encoder to the next.
  for (const source of [file([video()]), file([video(hdr)])]) {
    for (const inputs of [{}, { video: 'h265', keep_hdr: 'true' }]) {
      const target = plan(source, inputs);
      const rate = `-b:v ${target.kbps}k -maxrate:v ${2 * target.kbps}k -bufsize:v ${4 * target.kbps}k`;
      for (const { encoder } of pipelines(target)) {
        const args = encoder.args.join(' ');
        assert.ok(args.includes(rate), `${encoder.name}: ${args}`);
        assert.doesNotMatch(args, /-global_quality|-qp |-cq |-crf /);
      }
    }
  }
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

// Two hours, 24 GB: 12 GB an hour.
const heavy = (extra = {}, size = {}) => ({
  ...file([video({ width: 1920, height: 1080, codec_name: 'h264', ...size, ...extra }), audio()]),
  duration: 7200,
  file_size: 24 * 1024,
});
const limit = { large_gb_per_hour: '5' };

test('a file at the target is converted for its size only when a limit is set', () => {
  assert.deepEqual(plan(heavy()), { done: true });
  assert.deepEqual(plan(heavy(), { large_gb_per_hour: '0' }), { done: true });
  assert.deepEqual(plan(heavy(), { large_gb_per_hour: '13' }), { done: true });
  const found = plan(heavy(), limit);
  assert.deepEqual([found.width, found.height, found.kbps], [1920, 1080, 5000]);
  // Without a duration nobody knows how much room an hour takes.
  assert.deepEqual(plan({ ...heavy(), duration: undefined }, limit), { done: true });
});

test('a large file is never scaled up and gets the bit rate of its own size', () => {
  const found = plan(heavy({}, { width: 1280, height: 720 }), limit);
  assert.deepEqual([found.width, found.height, found.kbps], [1280, 720, 3000]);
  const scope = plan(heavy({}, { width: 1920, height: 800 }), limit);
  assert.deepEqual([scope.width, scope.height, scope.kbps], [1920, 800, 5000]);
});

test('the converted video is marked as Filmarr\'s', () => {
  for (const found of [plan(file([video()])), plan(heavy(), limit)]) {
    assert.ok(found.streamArgs.includes('-metadata:s:v:0 handler_name=Filmarr'), found.streamArgs.join(' '));
  }
});

test('what Filmarr converted is never converted again for its size', () => {
  // High quality with the audio kept can still be above the limit: it must not go round again.
  // MKV writes the mark in capitals.
  for (const tags of [{ HANDLER_NAME: 'Filmarr' }, { handler_name: 'Filmarr' }]) {
    assert.deepEqual(plan(heavy({ tags }), limit), { done: true });
  }
  // Tdarr asks the plugin again about its own output, before Filmarr replaces anything.
  const output = { ...heavy(), file: '/temp/Film-TdarrCacheFile-ab12.mkv' };
  assert.deepEqual(plan(output, limit), { done: true });
  // A lower target is another matter.
  assert.equal(plan(heavy({ tags: { HANDLER_NAME: 'Filmarr' } }), { target: '720' }).height, 720);
  assert.deepEqual(plan(heavy({ tags: { handler_name: 'VideoHandler' } }), limit).height, 1080);
});
