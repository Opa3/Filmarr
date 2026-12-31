/*
 * Filmarr's Tdarr plugin: convert a video that is larger than the target resolution down to it,
 * and, when asked, one at the target that takes more room per hour than a limit.
 *
 * Filmarr uploads this file to Tdarr as a local plugin and overwrites it on every change, so do
 * not edit it there. It needs nothing but Node and the ffmpeg of the Tdarr node: no community
 * plugins, no downloads.
 *
 * `plan()` decides from the ffprobe data alone what to do and is tested without ffmpeg. `plugin()`
 * then finds out which of the node's ways to convert really work (graphics unit first, processor
 * last) by trying each on the first frames of the file.
 */

const ID = 'Tdarr_Plugin_filmarr_downscale';
const MARK = 'FILMARR ';
const RENDER_NODE = '/dev/dri/renderD128';

const TARGETS = { 1080: [1920, 1080], 720: [1280, 720] };
// A file only just above the target (1088 lines, 1998 pixels wide) is left alone.
const TOLERANCE = 1.1;

// Average video bit rate in kbit/s; two hours of "medium" 1080p H.264 with 5.1 sound are about
// 5 GB. A bit rate and not a quality number: the same number gives very different sizes from one
// encoder to the next, and Quick Sync's left a clean film with about 2 Mbit/s.
const BITRATES = {
  1080: { h264: { high: 8000, medium: 5000, small: 3000 }, hevc: { high: 5500, medium: 3500, small: 2000 } },
  720: { h264: { high: 4500, medium: 3000, small: 1800 }, hevc: { high: 3000, medium: 2000, small: 1200 } },
};
// A source that already has a low bit rate gets no more than this part of it, to end up smaller.
const SOURCE_SHARE = 0.7;
// The video of a converted file is named so (MKV and MP4 both keep the name). Its size never
// makes it a candidate again.
const HANDLER = 'Filmarr';

const IMAGE_SUBTITLES = ['hdmv_pgs_subtitle', 'dvd_subtitle', 'dvb_subtitle', 'xsub'];
const STYLED_SUBTITLES = ['ass', 'ssa'];
// What a Matroska or MP4 file can hold. Anything else (teletext, closed captions) is left out.
const SUBTITLES = [...IMAGE_SUBTITLES, ...STYLED_SUBTITLES, 'subrip', 'srt', 'webvtt', 'mov_text', 'text'];
// Audio that MP4 players take when the audio is kept as it is.
const MP4_AUDIO = ['aac', 'ac3', 'eac3', 'mp3'];

const input = (name, defaultValue, tooltip) => ({
  name,
  type: 'string',
  defaultValue,
  inputUI: { type: 'text' },
  tooltip,
});

const details = () => ({
  id: ID,
  Stage: 'Pre-processing',
  Name: 'Filmarr: verkleinern',
  Type: 'Video',
  Operation: 'Transcode',
  Description: 'Uploaded by Filmarr. Converts videos that are bigger than wanted.',
  Version: '1.00',
  Tags: 'pre-processing,ffmpeg,qsv,vaapi,nvenc',
  Inputs: [
    input('target', '1080', '1080 or 720'),
    input('video', 'h264', 'h264 or h265'),
    input('audio', 'aac', 'aac or copy'),
    input('container', 'keep', 'keep or mp4'),
    input('quality', 'medium', 'high, medium or small'),
    input('keep_hdr', 'false', 'true keeps HDR (h265 only)'),
    input('large_gb_per_hour', '0', 'also convert a file at the target from this many GB an hour, 0: never'),
  ],
});

function withDefaults(given) {
  const values = given || {};
  const inputs = {};
  details().Inputs.forEach((item) => {
    const value = values[item.name];
    inputs[item.name] = value === undefined || value === '' ? item.defaultValue : String(value);
  });
  return inputs;
}

const streamsOf = (file, type) => ((file.ffProbeData || {}).streams || []).filter((s) => s.codec_type === type);

const isCover = (stream) => Boolean(stream.disposition && stream.disposition.attached_pic);

const even = (value) => Math.max(2, Math.round(value / 2) * 2);

// Tags that describe the old, much bigger stream (mkvmerge statistics): wrong after a conversion,
// and Jellyfin would take the old bit rate from them.
const staleTags = (stream) =>
  Object.keys(stream.tags || {}).filter((key) => /^(BPS|NUMBER_OF_|_STATISTICS_|DURATION)/i.test(key));

const clearTags = (specifier, stream) => staleTags(stream).map((key) => `-metadata:s:${specifier} ${key}=`);

function audioArguments(audios, convert) {
  const args = [];
  audios.forEach((stream, index) => {
    const channels = stream.channels || 2;
    if (!convert || (stream.codec_name === 'aac' && channels <= 6)) return;
    const out = Math.min(channels, 6);
    const bitrate = out > 2 ? '448k' : out === 2 ? '192k' : '128k';
    args.push(`-c:a:${index} aac`, `-b:a:${index} ${bitrate}`);
    // "5.1(side)" would be written as a custom layout that browsers cannot play.
    if (out === 6) args.push(`-filter:a:${index} aformat=channel_layouts=5.1`);
    else if (channels > out) args.push(`-ac:a:${index} ${out}`);
    args.push(...clearTags(`a:${index}`, stream));
  });
  return args;
}

function subtitleArguments(subtitles, container) {
  const args = [];
  subtitles.forEach((stream, index) => {
    if (container === 'mp4' && stream.codec_name !== 'mov_text') args.push(`-c:s:${index} mov_text`);
    else if (container === 'mkv' && stream.codec_name === 'mov_text') args.push(`-c:s:${index} srt`);
  });
  return args;
}

// The bit rate of the whole file in kbit/s, 0 when the size or the duration is unknown.
function sourceRate(file) {
  const bytes = Number((file.statSync || {}).size) || Number(file.file_size) * 1048576;
  const seconds = Number(file.duration) || Number(((file.ffProbeData || {}).format || {}).duration);
  return bytes > 0 && seconds > 0 ? (bytes * 8) / seconds / 1000 : 0;
}

// Whether the file takes at least `large_gb_per_hour` GB an hour.
function tooHeavy(file, inputs) {
  const limit = Number(inputs.large_gb_per_hour) || 0;
  return limit > 0 && sourceRate(file) >= (limit * 1024 ** 3 * 8) / 3600 / 1000;
}

// Written by Filmarr: by the mark on the video, or because Tdarr asks about its own output,
// which has no mark when ffmpeg did not keep it.
const wasConverted = (file, video) =>
  String(file.file || file._id).includes('-TdarrCacheFile-') ||
  Object.entries(video.tags || {}).some(([key, value]) => key.toLowerCase() === 'handler_name' && value === HANDLER);

/*
 * What to do with a file: {done: true} (nothing to make smaller), {skip: reason}, or everything
 * about the conversion that does not depend on the hardware.
 */
function plan(file, given) {
  const inputs = withDefaults(given);
  const video = streamsOf(file, 'video').find((s) => !isCover(s));
  if (!video || !video.width || !video.height) return { skip: 'no_video' };

  const resolution = TARGETS[inputs.target] ? inputs.target : '1080';
  const [maxWidth, maxHeight] = TARGETS[resolution];
  const fits = video.width <= maxWidth * TOLERANCE && video.height <= maxHeight * TOLERANCE;
  // A file at the target is only converted for its size, and only once.
  if (fits && (!tooHeavy(file, inputs) || wasConverted(file, video))) return { done: true };

  const dovi = (video.side_data_list || []).find((d) => d.side_data_type === 'DOVI configuration record');
  // Without a compatible base layer (profile 5) the colours would come out wrong: leave it.
  if (dovi && Number(dovi.dv_bl_signal_compatibility_id) === 0) return { skip: 'dolby_vision' };

  const factor = Math.min(1, maxWidth / video.width, maxHeight / video.height);
  const width = even(video.width * factor);
  const height = even(video.height * factor);
  const transfer = video.color_transfer;
  const hdr = transfer === 'smpte2084' || transfer === 'arib-std-b67';
  const codec = inputs.video === 'h265' ? 'hevc' : 'h264';
  const keepHdr = hdr && codec === 'hevc' && inputs.keep_hdr === 'true';
  // A file below the target (only converted for its size) gets the bit rate of its own size.
  const hd = width <= TARGETS[720][0] * TOLERANCE && height <= TARGETS[720][1] * TOLERANCE;
  const rates = BITRATES[hd ? 720 : resolution][codec];
  const wanted = rates[inputs.quality] || rates.medium;
  const whole = sourceRate(file);
  const kbps = whole ? Math.min(wanted, Math.round(whole * SOURCE_SHARE)) : wanted;

  const audios = streamsOf(file, 'audio');
  const convertAudio = inputs.audio !== 'copy';
  const subtitles = streamsOf(file, 'subtitle').map((stream, index) => ({ stream, index }));
  const kept = subtitles.filter(({ stream }) => SUBTITLES.includes(stream.codec_name));

  const source = String(file.container || '').toLowerCase();
  let container = ['mp4', 'm4v'].includes(source) ? source : 'mkv';
  if (inputs.container === 'mp4') container = 'mp4';
  const mp4Like = container === 'mp4' || container === 'm4v';
  const blocksMp4 =
    kept.some(({ stream }) => IMAGE_SUBTITLES.includes(stream.codec_name)) ||
    kept.some(({ stream }) => STYLED_SUBTITLES.includes(stream.codec_name)) ||
    (!convertAudio && audios.some((a) => !MP4_AUDIO.includes(a.codec_name)));
  if (mp4Like && blocksMp4) container = 'mkv';
  const format = container === 'mkv' ? 'mkv' : 'mp4';

  const maps = [`-map 0:${video.index}`];
  audios.forEach((_, index) => maps.push(`-map 0:a:${index}`));
  kept.forEach(({ index }) => maps.push(`-map 0:s:${index}`));
  // Fonts for styled subtitles.
  if (format === 'mkv') maps.push('-map 0:t?');

  const streamArgs = [
    ...audioArguments(audios, convertAudio),
    ...subtitleArguments(
      kept.map(({ stream }) => stream),
      format,
    ),
    ...clearTags('v:0', video),
    `-metadata:s:v:0 handler_name=${HANDLER}`,
  ];

  return {
    codec,
    container,
    width,
    height,
    videoIndex: video.index,
    hdr,
    keepHdr,
    transfer,
    primaries: video.color_primaries,
    space: video.color_space,
    kbps,
    maps,
    streamArgs,
    dropped: subtitles.length - kept.length,
  };
}

/* The ways to convert, best first. Each is tried on the file before it is used. */
function pipelines(target) {
  const { width, height, codec, hdr, keepHdr, transfer, kbps } = target;
  const size = `w=${width}:h=${height}`;
  const toneMap = hdr && !keepHdr;
  const deep = keepHdr ? 'p010' : 'nv12';
  const list = [];

  const rate = [`-b:v ${kbps}k`, `-maxrate:v ${2 * kbps}k`, `-bufsize:v ${4 * kbps}k`];
  const main10 = keepHdr ? ['-profile:v main10'] : [];
  const encoder = (name, extra) => ({ name, args: [`-c:v ${name}`, ...extra] });
  const qsv = () => encoder(`${codec}_qsv`, ['-preset slow', ...rate, ...main10]);
  const vaapi = () => encoder(`${codec}_vaapi`, [...rate, ...main10]);
  const nvenc = () => encoder(`${codec}_nvenc`, ['-preset p5', '-rc vbr', ...rate, ...main10]);
  const software = () => {
    const name = codec === 'hevc' ? 'libx265' : 'libx264';
    const extra = ['-preset medium', ...rate];
    if (name === 'libx264') extra.push('-profile:v high');
    return encoder(name, extra);
  };

  // The processor's HDR to SDR filters, for a picture that is already small.
  const toneMappers = [
    'tonemapx=tonemap=bt2390:desat=0:peak=100:t=bt709:m=bt709:p=bt709:format=yuv420p',
    'zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,' +
      'tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p',
  ];
  const qsvDecode = ['-hwaccel qsv', `-qsv_device ${RENDER_NODE}`, '-hwaccel_output_format qsv'];
  const vaapiDecode = ['-hwaccel vaapi', `-hwaccel_device ${RENDER_NODE}`, '-hwaccel_output_format vaapi'];
  const cudaDecode = ['-hwaccel cuda', '-hwaccel_output_format cuda'];

  if (toneMap) {
    // Intel's own tone mapping comes out dark, and vpp_qsv leaves it out for a file without
    // mastering data while labelling the result SDR. So the graphics unit decodes and scales,
    // the processor tone maps, the graphics unit encodes.
    toneMappers.forEach((mapper) => {
      const onProcessor = `format=p010,hwdownload,format=p010le,${mapper},format=nv12`;
      list.push({ id: 'qsv', input: qsvDecode, filter: `vpp_qsv=${size}:${onProcessor}`, encoder: qsv() });
      list.push({
        id: 'vaapi',
        input: [`-vaapi_device ${RENDER_NODE}`, '-hwaccel vaapi', '-hwaccel_output_format vaapi'],
        filter: `scale_vaapi=${size}:${onProcessor},hwupload`,
        encoder: vaapi(),
      });
    });
    // NVIDIA tone maps HDR10 well on its own.
    if (transfer === 'smpte2084') {
      const filter = `scale_cuda=${size},tonemap_cuda=tonemap=bt2390:format=yuv420p:p=bt709:t=bt709:m=bt709`;
      list.push({ id: 'nvenc', input: cudaDecode, filter, encoder: nvenc() });
    }
  } else {
    list.push({ id: 'qsv', input: qsvDecode, filter: `vpp_qsv=${size}:format=${deep}`, encoder: qsv() });
    list.push({ id: 'vaapi', input: vaapiDecode, filter: `scale_vaapi=${size}:format=${deep}`, encoder: vaapi() });
    const filter = `scale_cuda=${size}:format=${keepHdr ? 'p010le' : 'yuv420p'}`;
    list.push({ id: 'nvenc', input: cudaDecode, filter, encoder: nvenc() });
  }

  // Scale first: tone mapping then only has a quarter of the pixels to work on.
  const scale = `scale=${width}:${height}:flags=lanczos`;
  const software8 = toneMap
    ? toneMappers.map((mapper) => `${scale},${mapper}`)
    : [`${scale},format=${keepHdr ? 'yuv420p10le' : 'yuv420p'}`];
  const hardwarePixels = keepHdr ? 'p010le' : 'nv12';

  software8.forEach((filter) => {
    const upload = `${filter},format=${hardwarePixels}`;
    list.push({ id: 'cpu+qsv', input: [], filter: upload, encoder: qsv() });
    list.push({ id: 'cpu+vaapi', input: [`-vaapi_device ${RENDER_NODE}`], filter: `${upload},hwupload`, encoder: vaapi() });
    list.push({ id: 'cpu+nvenc', input: [], filter: upload, encoder: nvenc() });
  });
  software8.forEach((filter) => list.push({ id: 'cpu', input: [], filter, encoder: software() }));
  return list;
}

/* Run a few frames through a pipeline. Returns '' when it works, else what ffmpeg said. */
function probe(run, ffmpeg, path, target, pipeline) {
  const split = (parts) => parts.join(' ').split(' ').filter(Boolean);
  try {
    run(
      ffmpeg,
      [
        '-hide_banner',
        '-nostdin',
        '-loglevel',
        'error',
        ...split(pipeline.input),
        '-i',
        path,
        '-map',
        `0:${target.videoIndex}`,
        '-frames:v',
        '8',
        '-vf',
        pipeline.filter,
        ...split(pipeline.encoder.args),
        '-f',
        'null',
        '-',
      ],
      { timeout: 180000, stdio: ['ignore', 'ignore', 'pipe'] },
    );
    return '';
  } catch (error) {
    const said = String((error && (error.stderr || error.message)) || error);
    return said.trim().split('\n').slice(-2).join(' | ').slice(-300) || 'failed';
  }
}

function outputArguments(target, pipeline) {
  const args = [...target.maps, '-c copy', `-vf ${pipeline.filter}`, ...pipeline.encoder.args];
  if (target.hdr && !target.keepHdr) args.push('-color_primaries bt709', '-color_trc bt709', '-colorspace bt709');
  if (target.keepHdr) {
    args.push(`-color_primaries ${target.primaries || 'bt2020'}`, `-color_trc ${target.transfer}`);
    args.push(`-colorspace ${target.space || 'bt2020nc'}`);
  }
  args.push(...target.streamArgs);
  if (target.container !== 'mkv') {
    args.push('-movflags +faststart');
    if (target.codec === 'hevc') args.push('-tag:v hvc1');
  }
  args.push('-max_muxing_queue_size 4096');
  return args;
}

const plugin = (file, librarySettings, inputs, otherArguments, execFile) => {
  const response = {
    processFile: false,
    preset: '',
    container: `.${file.container}`,
    handBrakeMode: false,
    FFmpegMode: true,
    reQueueAfter: false,
    infoLog: '',
  };
  const report = (result) => {
    response.infoLog += `${MARK}${JSON.stringify(result)}\n`;
  };

  const target = plan(file, inputs);
  if (target.done) {
    report({ result: 'done' });
    return response;
  }
  if (target.skip) {
    report({ result: 'skip', reason: target.skip });
    return response;
  }

  // eslint-disable-next-line global-require
  const run = typeof execFile === 'function' ? execFile : require('child_process').execFileSync;
  const ffmpeg = (otherArguments && otherArguments.ffmpegPath) || 'ffmpeg';
  const path = file.file || file._id;
  let pipeline = null;
  for (const candidate of pipelines(target)) {
    const failure = probe(run, ffmpeg, path, target, candidate);
    if (!failure) {
      pipeline = candidate;
      break;
    }
    response.infoLog += `${candidate.id} ${candidate.encoder.name}: ${failure}\n`;
  }
  if (!pipeline) {
    report({ result: 'skip', reason: 'no_encoder' });
    return response;
  }

  response.processFile = true;
  response.container = `.${target.container}`;
  // Extra probing finds subtitle tracks that start late.
  const inputArgs = ['-analyzeduration 100M', '-probesize 100M', ...pipeline.input];
  response.preset = `${inputArgs.join(' ')}<io>${outputArguments(target, pipeline).join(' ')}`;
  report({
    result: 'convert',
    pipeline: pipeline.id,
    encoder: pipeline.encoder.name,
    width: target.width,
    height: target.height,
    hdr: target.hdr,
    keep_hdr: target.keepHdr,
    kbps: target.kbps,
    container: target.container,
    dropped_subtitles: target.dropped,
  });
  return response;
};

module.exports.details = details;
module.exports.plugin = plugin;
module.exports.plan = plan;
module.exports.pipelines = pipelines;
