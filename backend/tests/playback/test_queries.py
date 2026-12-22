"""Reading the playbacks: most played, and when a title was watched last."""

from datetime import timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from filmarr.core.playback.queries import last_watched, plays_per_title
from filmarr.db.models.titles import Title
from tests.playback.support import demo_watch


async def test_most_played_and_last_watched_in_the_demo_world(
    session_factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    demo = await demo_watch(session_factory, tmp_path)
    await demo.watcher.tick()
    now = demo.clock()

    async with session_factory() as session:
        ids = {title.name: title.id for title in await session.scalars(select(Title))}
        top = await plays_per_title(session, limit=2)
        month = await plays_per_title(session, since=now - timedelta(days=30))
        watched = await last_watched(session)
        some = await last_watched(session, [ids["Dark"], ids["Shōgun"]])

    names = {title_id: name for name, title_id in ids.items()}
    assert names[top[0].title_id] == "Dark"
    assert top[0].plays >= 23
    assert len(top) == 2
    assert top[0].plays >= top[1].plays
    recent = {names[entry.title_id] for entry in month}
    assert {"Dark", "Severance", "Inception"} <= recent
    assert not {"Slow Horses", "Blade Runner 2049"} & recent
    # Nobody has seen "Shōgun"; "Slow Horses" was seen about 160 days ago.
    assert ids["Shōgun"] not in watched
    slow_horses = watched[ids["Slow Horses"]]
    assert slow_horses is not None
    assert now - timedelta(days=170) < slow_horses < now - timedelta(days=150)
    dark = watched[ids["Dark"]]
    assert dark is not None
    assert now - dark < timedelta(hours=1), "Alex watches Dark right now"
    assert set(some) == {ids["Dark"]}
