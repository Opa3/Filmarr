"""What Bazarr of the demo world answers besides the missing subtitles (FP-16): its providers
(one of them blocked), its queue, the subtitles of films and episodes, and the hits of a
search by hand. Searching, loading and lifting blocks are refused like every other change in
the demo world, so pictures and tests stay the same each time.
"""

from datetime import timedelta

from filmarr.integrations.subtitles.base import (
    EpisodeSubtitles,
    MovieSubtitles,
    ProviderStatus,
    SeriesSubtitles,
    Subtitle,
    SubtitleCandidate,
    SubtitleJob,
    SubtitleJobState,
    SubtitleLanguage,
)

from .world import ENGLISH_FORCED, GERMAN, DemoWorld, episode_id

ENGLISH = SubtitleLanguage(code="en", name="English", code3="eng")


def providers(world: DemoWorld) -> tuple[ProviderStatus, ...]:
    return (
        ProviderStatus(name="opensubtitlescom", ok=True),
        ProviderStatus(
            name="addic7ed",
            ok=False,
            reason="TooManyRequests",
            blocked_until=world.now + timedelta(hours=11),
        ),
        ProviderStatus(name="podnapisi", ok=True),
        ProviderStatus(name="embeddedsubtitles", ok=True),
    )


def jobs(world: DemoWorld) -> tuple[SubtitleJob, ...]:
    return (
        SubtitleJob(
            id=12,
            name="Searching missing subtitles for Shōgun (2024)",
            state=SubtitleJobState.COMPLETED,
            updated_at=world.ago(minutes=35),
            progress=1.0,
            message="No subtitles found",
        ),
        SubtitleJob(
            id=11,
            name="Searching missing subtitles for Blade Runner 2049 (2017)",
            state=SubtitleJobState.COMPLETED,
            updated_at=world.ago(hours=3),
            progress=1.0,
            message="No subtitles found",
        ),
    )


def movie(world: DemoWorld, radarr_id: int) -> MovieSubtitles | None:
    spec = next((m for m in world.movie_specs() if m.radarr_id == radarr_id), None)
    if spec is None:
        return None
    missing = next((w.missing for w in world.wanted_movies() if w.radarr_id == radarr_id), ())
    present = [Subtitle(language=ENGLISH, embedded=True)]
    if GERMAN not in missing:
        present.append(Subtitle(language=GERMAN, embedded=False, size=84_000))
    return MovieSubtitles(
        radarr_id=radarr_id,
        title=spec.title,
        year=spec.year,
        imdb_id=spec.imdb_id,
        profile_id=1,
        subtitles=tuple(present) if spec.has_file else (),
        missing=missing if spec.has_file else (),
    )


def series(world: DemoWorld, sonarr_series_id: int) -> SeriesSubtitles | None:
    spec = next((s for s in world.series_specs() if s.sonarr_id == sonarr_series_id), None)
    if spec is None:
        return None
    every = episodes(world, sonarr_series_id)
    return SeriesSubtitles(
        sonarr_series_id=sonarr_series_id,
        title=spec.title,
        year=spec.year,
        tvdb_id=spec.tvdb_id,
        imdb_id=spec.imdb_id,
        profile_id=1,
        episode_file_count=len(every),
        episode_missing_count=sum(1 for episode in every if episode.missing),
    )


def episodes(world: DemoWorld, sonarr_series_id: int) -> tuple[EpisodeSubtitles, ...]:
    spec = next((s for s in world.series_specs() if s.sonarr_id == sonarr_series_id), None)
    if spec is None:
        return ()
    wanted = {
        w.sonarr_episode_id: w.missing
        for w in world.wanted_episodes()
        if w.sonarr_series_id == sonarr_series_id
    }
    found: list[EpisodeSubtitles] = []
    for season in spec.seasons:
        for number in range(1, season.files + 1):
            key = episode_id(sonarr_series_id, season.number, number)
            missing = wanted.get(key, ())
            present = [
                Subtitle(language=language, embedded=False, size=42_000)
                for language in (GERMAN, ENGLISH_FORCED)
                if language not in missing
            ]
            found.append(
                EpisodeSubtitles(
                    sonarr_series_id=sonarr_series_id,
                    sonarr_episode_id=key,
                    season=season.number,
                    episode=number,
                    title=f"Episode {number}",
                    subtitles=(Subtitle(language=ENGLISH, embedded=True), *present),
                    missing=missing,
                )
            )
    return tuple(found)


def episode(world: DemoWorld, sonarr_episode_id: int) -> EpisodeSubtitles | None:
    series_id = sonarr_episode_id // 10_000
    return next(
        (e for e in episodes(world, series_id) if e.sonarr_episode_id == sonarr_episode_id), None
    )


def candidates(
    release: str, missing: tuple[SubtitleLanguage, ...]
) -> tuple[SubtitleCandidate, ...]:
    """Three hits per missing language: a good one, a hearing impaired one, a poor one."""
    found: list[SubtitleCandidate] = []
    for language in missing or (GERMAN,):
        found += [
            SubtitleCandidate(
                provider="opensubtitlescom",
                language=language,
                score=0.93,
                release_names=(release,),
                uploader="kinofan",
                matches=("release_group", "resolution", "source", "year"),
                misses=("hash",),
                handle=f"demo-opensubtitlescom-{language.code}-{language.forced}",
            ),
            SubtitleCandidate(
                provider="podnapisi",
                language=language.model_copy(update={"hearing_impaired": not language.forced}),
                score=0.81,
                release_names=(release.replace("-DEMO", "-OTHER"),),
                matches=("resolution", "source", "year"),
                misses=("release_group", "hash"),
                handle=f"demo-podnapisi-{language.code}-{language.forced}",
            ),
            SubtitleCandidate(
                provider="opensubtitlescom",
                language=language,
                score=0.54,
                release_names=(release.split(".")[0] + ".WEBRip.x264",),
                uploader="anonymous",
                matches=("year",),
                misses=("release_group", "resolution", "source", "hash"),
                handle=f"demo-opensubtitlescom-poor-{language.code}-{language.forced}",
            ),
        ]
    return tuple(sorted(found, key=lambda candidate: -candidate.score))
