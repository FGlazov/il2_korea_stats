from django.db import migrations


class Migration(migrations.Migration):
    """`captured_depth_m` becomes `enemy_depth_m`: stored for every pilot down on enemy ground, captured or not
    (maintainer 2026-12-09, Yalu sortie 2184). `reprocess --all` fills the escaped ones."""

    dependencies = [
        ("il2ks_db", "0014_effectiveness_captures"),
    ]

    operations = [
        migrations.RenameField(
            model_name="playersortie",
            old_name="captured_depth_m",
            new_name="enemy_depth_m",
        ),
    ]
