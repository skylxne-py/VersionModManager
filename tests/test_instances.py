import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from vmm import accounts, fabric, instances, launcher, mojang
from vmm.accounts import Account
from vmm.instances import Instance, split_args
from vmm.library import Library

WINDOWS = mock.patch.multiple(mojang, _os_name=lambda: "windows", _arch=lambda: "x86_64")


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class TempCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.mc = self.root / "mc"
        self.mc.mkdir()
        self.library = Library(self.root / "library")
        self.folder = self.library.create("Test", "1.21")
        self.instance = Instance(self.folder)


class AccountTests(TempCase):
    def store(self, token, hours, filename="launcher_accounts.json", active="a"):
        expires = (datetime.now(timezone.utc) + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
        write_json(self.mc / filename, {"activeAccountLocalId": active, "accounts": {
            "b": {"localId": "b", "accessToken": "", "minecraftProfile": {"id": "u2", "name": "Two"}},
            "a": {"localId": "a", "accessToken": token, "accessTokenExpiresAt": expires,
                  "minecraftProfile": {"id": "u1", "name": "One"}},
            "c": {"localId": "c", "accessToken": "x"}}})

    def test_blank_token_is_offline_and_unowned_accounts_are_ignored(self):
        self.store("", 5)
        found = accounts.load_accounts(self.mc)
        self.assertEqual([a.name for a in found], ["One", "Two"])
        self.assertFalse(found[0].online)

    def test_token_usable_only_until_it_expires(self):
        self.store("secret", 5)
        account = accounts.load_accounts(self.mc)[0]
        self.assertTrue(account.online)
        self.assertNotIn("secret", repr(account))
        self.store("secret", -1)
        self.assertFalse(accounts.load_accounts(self.mc)[0].online)

    def test_missing_or_broken_files(self):
        self.assertEqual(accounts.load_accounts(self.mc), [])
        (self.mc / "launcher_accounts.json").write_text("{oops", encoding="utf-8")
        self.assertEqual(accounts.load_accounts(self.mc), [])


class RuleTests(unittest.TestCase):
    @WINDOWS
    def test_os_and_features(self):
        self.assertTrue(mojang.rules_allow([{"action": "allow"}]))
        self.assertFalse(mojang.rules_allow([{"action": "allow", "os": {"name": "osx"}}]))
        self.assertFalse(mojang.rules_allow(
            [{"action": "allow"}, {"action": "disallow", "os": {"name": "windows"}}]))
        demo = [{"action": "allow", "features": {"is_demo_user": True}}]
        self.assertFalse(mojang.rules_allow(demo))
        self.assertTrue(mojang.rules_allow(demo, {"is_demo_user": True}))

    @WINDOWS
    def test_version_ranges_never_both_match(self):
        edge = "10.0.17134"
        low = [{"action": "allow", "os": {"name": "windows", "versionRange": {"max": edge}}}]
        high = [{"action": "allow", "os": {"name": "windows", "versionRange": {"min": edge}}}]
        for build, expected in (("10.0.9999", (True, False)), (edge, (False, True)),
                                ("10.0.26300", (False, True))):
            with mock.patch("platform.version", return_value=build):
                self.assertEqual((mojang.rules_allow(low), mojang.rules_allow(high)), expected)


class CommandTests(TempCase):
    def setUp(self):
        super().setUp()
        write_json(self.mc / "versions/1.21/1.21.json", {
            "id": "1.21", "type": "release", "mainClass": "vanilla.Main",
            "assetIndex": {"id": "17"}, "downloads": {"client": {"url": "u", "size": 3}},
            "arguments": {
                "game": ["--username", "${auth_player_name}", "--accessToken",
                         "${auth_access_token}", "--gameDir", "${game_directory}",
                         {"rules": [{"action": "allow", "features": {"is_demo_user": True}}],
                          "value": "--demo"}],
                "jvm": ["-cp", "${classpath}"]},
            "libraries": [
                {"name": "org.ow2.asm:asm:9.6", "downloads": {"artifact": {
                    "path": "asm-9.6.jar", "url": "u"}}},
                {"name": "org.lwjgl:lwjgl:3.3.3:natives-windows", "downloads": {"artifact": {
                    "path": "lwjgl-natives.jar", "url": "u"}}}]})
        write_json(self.mc / "versions/fabric-loader-0.16.9-1.21/fabric-loader-0.16.9-1.21.json", {
            "id": "fabric-loader-0.16.9-1.21", "inheritsFrom": "1.21", "mainClass": "fabric.Knot",
            "arguments": {"game": [], "jvm": ["-DFabric=1"]},
            "libraries": [{"name": "org.ow2.asm:asm:9.7", "url": "https://maven.fabricmc.net/"}]})

    def command(self, account=None):
        meta = mojang.resolve_version(self.mc, launcher.ensure_loader(self.mc, self.instance))
        libraries, _ = mojang.library_files(self.mc, meta)
        return launcher.build_command(
            Path("java"), meta, self.instance, account or Account("One", "u1"), self.mc,
            [d.dest for d in libraries], self.root / "natives", self.mc / "assets")

    def test_fabric_replaces_game_library_and_merges_arguments(self):
        command = self.command()
        classpath = command[command.index("-cp") + 1]
        self.assertIn("asm-9.7.jar", classpath)
        self.assertNotIn("asm-9.6.jar", classpath)
        self.assertIn("lwjgl-natives.jar", classpath)
        self.assertIn("-DFabric=1", command)
        self.assertIn("fabric.Knot", command)
        self.assertNotIn("--demo", command)
        self.assertFalse([a for a in command if "${" in a])
        self.assertEqual(command[command.index("--gameDir") + 1], str(self.instance.game_dir))

    def test_token_only_used_while_valid(self):
        now = datetime.now(timezone.utc)
        for hours, expected in ((1, "tok"), (-1, "0")):
            command = self.command(Account("One", "u1", "tok", now + timedelta(hours=hours)))
            self.assertEqual(command[command.index("--accessToken") + 1], expected)

    def test_vanilla_memory_and_custom_args(self):
        self.instance.config.loader = "vanilla"
        self.assertIn("-Xmx2G", self.command())
        self.instance.config.memory_mb = 6144
        self.instance.config.jvm_args = r'-Da="C:\My Dir\x" -XX:+UseZGC'
        command = self.command()
        self.assertIn("vanilla.Main", command)
        self.assertEqual(command[1:4], [r"-Da=C:\My Dir\x", "-XX:+UseZGC", "-Xmx6144M"])

    def test_chosen_memory_replaces_recommended_heap_flags(self):
        meta = {"arguments": {"default-user-jvm": [{"value": ["-Xms2G", "-Xmx4G", "-XX:+UseZGC"]}]}}
        self.assertEqual(launcher.user_jvm_args(meta, self.instance),
                         ["-Xms2G", "-Xmx4G", "-XX:+UseZGC"])
        self.instance.config.memory_mb = 8192
        self.assertEqual(launcher.user_jvm_args(meta, self.instance), ["-XX:+UseZGC", "-Xmx8192M"])

    def test_newest_installed_loader_wins(self):
        write_json(self.mc / "versions/fabric-loader-0.9.3-1.21/fabric-loader-0.9.3-1.21.json", {})
        self.assertEqual(launcher.ensure_loader(self.mc, self.instance), "fabric-loader-0.16.9-1.21")

    def test_client_jar_beside_loader_is_reused(self):
        meta = mojang.resolve_version(self.mc, "fabric-loader-0.16.9-1.21")
        self.assertEqual(mojang.client_jar(self.mc, meta).dest.name, "1.21.jar")
        (self.mc / "versions/fabric-loader-0.16.9-1.21/fabric-loader-0.16.9-1.21.jar").write_bytes(b"abc")
        self.assertEqual(mojang.client_jar(self.mc, meta).dest.name, "fabric-loader-0.16.9-1.21.jar")

    def test_unclosed_quote(self):
        with self.assertRaises(ValueError):
            split_args('-Da="oops')


class HandOffTests(CommandTests):
    def hand_off(self, running):
        with mock.patch.object(launcher, "launcher_is_running", return_value=running), \
                mock.patch.object(launcher, "_launcher_command", return_value=["x"]), \
                mock.patch.object(launcher.subprocess, "Popen") as popen:
            launcher.hand_off(self.mc, self.instance)
            return popen

    def test_profile_written_then_reused_while_launcher_runs(self):
        other = {"name": "mine", "gameDir": "keep"}
        write_json(self.mc / "launcher_profiles.json", {"profiles": {"other": other}, "version": 6})
        self.instance.config.memory_mb = 4096
        with self.assertRaises(launcher.LauncherRunning):
            self.hand_off(True)
        self.assertEqual(len(fabric.read_launcher_profiles(self.mc)["profiles"]), 1)

        self.hand_off(False).assert_called_once()
        data = fabric.read_launcher_profiles(self.mc)
        profile = data["profiles"][launcher.profile_key(self.instance)]
        self.assertEqual(profile["gameDir"], str(self.instance.game_dir))
        self.assertEqual(profile["lastVersionId"], "fabric-loader-0.16.9-1.21")
        self.assertEqual(profile["javaArgs"], "-Xmx4096M")
        self.assertEqual(data["profiles"]["other"], other)
        self.assertEqual(data["version"], 6)

        self.hand_off(True).assert_called_once()
        self.instance.config.memory_mb = 0
        with self.assertRaises(launcher.LauncherRunning):
            self.hand_off(True)


class ModSyncTests(TempCase):
    def names(self):
        return sorted(p.name for p in (self.instance.game_dir / "mods").iterdir())

    def test_only_managed_jars_are_removed(self):
        for name in ("a.jar", "b.jar"):
            (self.folder.path / name).write_bytes(name.encode())
        self.instance.sync_mods()
        (self.instance.game_dir / "mods" / "by-hand.jar").write_bytes(b"x")
        self.folder.set_enabled("b.jar", False)
        self.instance.sync_mods()
        self.assertEqual(self.names(), ["a.jar", "by-hand.jar"])
        self.instance.config.loader = "vanilla"
        self.instance.sync_mods()
        self.assertEqual(self.names(), ["by-hand.jar"])

    def test_game_folder_is_not_mistaken_for_mods(self):
        (self.folder.path / "a.jar").write_bytes(b"a")
        self.instance.sync_mods()
        self.assertEqual(self.folder.count(), (1, 1))


class ImportTests(TempCase):
    def test_never_overwrites_and_skips_existing_worlds(self):
        (self.mc / "options.txt").write_text("from launcher")
        (self.mc / "config/sub").mkdir(parents=True)
        (self.mc / "config/sub/mod.json").write_text("{}")
        for world in ("Old", "New"):
            (self.mc / "saves" / world).mkdir(parents=True)
            (self.mc / "saves" / world / "level.dat").write_text("theirs")
        game = self.instance.game_dir
        (game / "saves/Old").mkdir(parents=True)
        (game / "options.txt").write_text("mine")

        copied, skipped = instances.import_from(self.mc, game, ["options", "config", "saves"])
        self.assertEqual((copied, skipped), (2, ["Old"]))
        self.assertEqual((game / "options.txt").read_text(), "mine")
        self.assertTrue((game / "config/sub/mod.json").is_file())
        self.assertFalse((game / "saves/Old/level.dat").exists())
        self.assertEqual(self.instance.worlds(), ["New", "Old"])


class InstanceTests(TempCase):
    def test_config_round_trip_and_bad_values(self):
        self.instance.config.memory_mb = 3072
        self.instance.save()
        again = Instance(self.folder)
        self.assertEqual(again.config, self.instance.config)
        write_json(self.folder.path / "instance.json", {"memory_mb": "lots", "future": 1, "id": "x"})
        self.assertEqual(Instance(self.folder).config, instances.InstanceConfig(id="x"))

    def test_duplicate_gets_its_own_identity(self):
        self.instance.save()
        (self.instance.game_dir / "saves/World").mkdir(parents=True)
        copy = Instance(instances.duplicate(self.library, self.folder, "Copy"))
        self.assertNotEqual(copy.config.id, self.instance.config.id)
        self.assertEqual(copy.worlds(), ["World"])


if __name__ == "__main__":
    unittest.main()
