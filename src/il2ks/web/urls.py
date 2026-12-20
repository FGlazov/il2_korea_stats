"""Public URLs. Names are a contract between templates (`{% url "web:..." %}`).

Paths are stable so shared links keep working (FR-WEB-13)."""

from django.urls import URLPattern, path

from il2ks.web.views import (
    achievements,
    aircraft,
    boards,
    health,
    language,
    leaderboards,
    live,
    maps,
    missions,
    pages,
    players,
    seo,
    setup,
    sorties,
    sprite,
    styleguide,
)

app_name = "web"
urlpatterns: list[URLPattern] = [
    path("", missions.home, name="home"),
    path("missions/", missions.mission_list, name="mission-list"),
    path("missions/<int:pk>/", missions.mission_detail, name="mission-detail"),
    path(
        "missions/<int:pk>/map.geojson", maps.mission_map, name="mission-map"
    ),  # overlays of the map pack's maps (doc 18)
    path("sorties/<int:pk>/map.geojson", maps.sortie_map, name="sortie-map"),
    path("hotspots/", maps.hotspots, name="hotspots"),  # ?range=yesterday|7d|30d|tour; 404 without a map pack
    path("hotspots/map.geojson", maps.hotspots_map, name="hotspots-map"),
    path("leaderboards/", leaderboards.leaderboard, name="leaderboards"),  # the air score board
    path("leaderboards/<slug:board>/", leaderboards.leaderboard, name="leaderboard"),  # ?tour= &aircraft= &sort=
    path("players/", players.player_search, name="player-search"),  # ?q=<name>
    path("players/<int:pk>/", players.player_detail, name="player-detail"),
    path("players/<int:pk>/sorties/", sorties.player_sorties, name="player-sorties"),  # ?aircraft=<GameObject pk>
    path("players/<int:pk>/killboard/", boards.player_killboard, name="player-killboard"),
    path("players/<int:pk>/streaks/", boards.player_streaks, name="player-streaks"),  # ?tour=: best streaks
    path("players/<int:pk>/streaks/history/", boards.player_streak_runs, name="player-streak-runs"),  # ?tour=
    path("streaks/", boards.streak_list, name="streak-list"),
    path("players/<int:pk>/achievements/", achievements.player_achievements, name="player-achievements"),
    path("achievements/", achievements.achievement_overview, name="achievements"),
    path("achievements/<slug:key>/", achievements.achievement_holders, name="achievement-holders"),  # ?tier=
    path("sorties/", sorties.all_sorties, name="sortie-list"),  # ?tour= &q= &aircraft= &seat= &sort= &cols=
    path("sorties/<int:pk>/", sorties.sortie_detail, name="sortie-detail"),
    path("aircraft/", aircraft.aircraft_list, name="aircraft-list"),  # ?sort=: per-type stats (FR-WEB-8)
    path("aircraft/<int:pk>/", aircraft.aircraft_detail, name="aircraft-detail"),  # pk = GameObject pk
    path("healthz", health.healthz, name="healthz"),  # uptime monitors: 200 / 503, never cached, no login
    path("healthz/", health.healthz),
    path("robots.txt", seo.robots_txt, name="robots"),
    path("sitemap.xml", seo.sitemap_index, name="sitemap"),  # one file, or an index of the files below
    path("sitemap-site.xml", seo.sitemap_site, name="sitemap-site"),
    path("sitemap-missions-<int:number>.xml", seo.sitemap_part, {"kind": "missions"}, name="sitemap-missions"),
    path("sitemap-players-<int:number>.xml", seo.sitemap_part, {"kind": "players"}, name="sitemap-players"),
    path("p/<slug:slug>/", pages.page, name="page"),  # a Markdown page of the navigation (`web.pages`, OQ-133)
    path("sprite.svg", sprite.icon_sprite, name="sprite"),  # all icons as <symbol>s, long-cached by ?v=<hash>
    path("language/", language.set_language, name="set-language"),  # ?language=<code>&next=<local url> (TD-24)
    path("live/", live.live_fragment, name="live"),  # HTMX fragment: online now, its own max-age (FR-ING-12)
    path("setup/", setup.setup, name="setup"),  # first run only: local, token-gated, 404 once setup is done
    path("_styleguide/", styleguide.styleguide, name="styleguide"),  # DEBUG only: 404 otherwise
    path("_errors/<int:code>/", styleguide.error_preview, name="error-preview"),  # DEBUG only: the real 404/500 pages
]
