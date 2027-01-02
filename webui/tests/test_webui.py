#!/usr/bin/env python3
"""Tests of the WebUI server that need neither the models nor the engine.

usage: python3 webui/tests/test_webui.py
"""
import asyncio
import base64
import json
import os
import random
import struct
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402  (also puts tools/ on the path)
import convert_lora  # noqa: E402
from app import meta  # noqa: E402
from app.jobs import FIELDS, expand, first_pass, normalize  # noqa: E402
from app.timing import Timing, left  # noqa: E402


def png(w=64, h=96, color=(10, 200, 30), text=None) -> bytes:
    raw = (b"\0" + bytes(color) * w) * h
    data = meta.PNG + meta._chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    return meta.png_with_text(data + meta._chunk(b"IDAT", zlib.compress(raw)) + meta._chunk(b"IEND", b""), text or {})


def lora(path, keys, seed=1, md=None):
    rng, header, blobs, at = random.Random(seed), {}, [], 0
    for k in keys:
        blob = rng.randbytes(4 if k.endswith("alpha") else 64)
        header[k] = {"dtype": "F32", "shape": [] if len(blob) == 4 else [4, 4], "data_offsets": [at, at + len(blob)]}
        blobs.append(blob)
        at += len(blob)
    if md:
        header["__metadata__"] = md
    head = json.dumps(header).encode()
    Path(path).write_bytes(struct.pack("<Q", len(head)) + head + b"".join(blobs))


KOHYA = ["lora_unet_blocks_0_self_attn_q_proj.lora_down.weight", "lora_unet_blocks_0_self_attn_q_proj.lora_up.weight",
         "lora_unet_blocks_0_self_attn_q_proj.alpha", "lora_te_layers_3_mlp_up_proj.lora_down.weight"]
COMFY = ["diffusion_model.blocks.0.self_attn.q_proj.lora_A.weight", "diffusion_model.blocks.0.self_attn.q_proj.lora_B.weight",
         "diffusion_model.blocks.0.self_attn.q_proj.alpha", "text_encoders.qwen3_06b.transformer.model.layers.3.mlp.up_proj.lora_A.weight"]
SDCPP = ["diffusion_model.blocks.0.self_attn.q_proj.lora_down.weight", "diffusion_model.blocks.0.self_attn.q_proj.lora_up.weight",
         "diffusion_model.blocks.0.self_attn.q_proj.alpha", "text_encoders.llm.model.layers.3.mlp.up_proj.lora_down.weight"]


class Folder(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name).resolve()

    def tearDown(self):
        self._tmp.cleanup()


class ConvertLora(Folder):
    def test_formats_lead_to_the_same_file(self):
        for keys, name in ((KOHYA, "sd-scripts"), (COMFY, "comfyui"), (SDCPP, "sdcpp")):
            lora(self.dir / "a.safetensors", keys)
            self.assertEqual(convert_lora.detect_format(convert_lora.read_header(self.dir / "a.safetensors")[0]), name)
            self.assertEqual(convert_lora.convert(self.dir / "a.safetensors", self.dir / "b.safetensors"), (3, 1, []))
            header, md, start = convert_lora.read_header(self.dir / "b.safetensors")
            self.assertEqual(list(header), SDCPP)
            src, dst = (self.dir / "a.safetensors").read_bytes(), (self.dir / "b.safetensors").read_bytes()
            self.assertEqual(src[convert_lora.read_header(self.dir / "a.safetensors")[2]:], dst[start:])
            self.assertEqual(start % 8, 0)

    def test_unknown_keys_are_left_out_without_holes(self):
        lora(self.dir / "a.safetensors", [KOHYA[0], "lora_unet_blocks_0_mystery.lora_down.weight", *KOHYA[1:]])
        self.assertEqual(convert_lora.convert(self.dir / "a.safetensors", self.dir / "b.safetensors")[2], ["lora_unet_blocks_0_mystery.lora_down.weight"])
        header, _, start = convert_lora.read_header(self.dir / "b.safetensors")
        at = 0
        for info in header.values():
            self.assertEqual(info["data_offsets"][0], at)
            at = info["data_offsets"][1]
        self.assertEqual((self.dir / "b.safetensors").stat().st_size, start + at)

    def test_converted_once_then_found(self):
        lora(self.dir / "x.safetensors", COMFY)
        first, fmt, skipped = convert_lora.ensure(str(self.dir / "x.safetensors"), str(self.dir / "loras"))
        self.assertEqual((fmt, skipped), ("comfyui", []))
        os.rename(first, self.dir / "loras" / "renamed.safetensors")
        again = convert_lora.ensure(str(self.dir / "x.safetensors"), str(self.dir / "loras"))
        self.assertEqual((again[0], again[2]), (str(self.dir / "loras" / "renamed.safetensors"), None))
        lora(self.dir / "x.safetensors", COMFY, seed=2)  # trained again under the same name: a new conversion
        self.assertEqual(convert_lora.ensure(str(self.dir / "x.safetensors"), str(self.dir / "loras"))[2], [])

    def test_not_a_lora(self):
        for content in (b"", b"hello", struct.pack("<Q", 1 << 40) + b"{}", struct.pack("<Q", 5) + b"{abc}"):
            (self.dir / "bad.safetensors").write_bytes(content)
            with self.assertRaises(ValueError):
                convert_lora.read_header(self.dir / "bad.safetensors")
        lora(self.dir / "other.safetensors", ["lora_unet_down_blocks_0_attentions_0_proj_in.lora_down.weight"])
        with self.assertRaises(ValueError):
            convert_lora.ensure(str(self.dir / "other.safetensors"), str(self.dir / "loras"))


class Metadata(Folder):
    def read(self, text):
        (self.dir / "p.png").write_bytes(png(text=text))
        info = meta.read(self.dir / "p.png")
        self.assertEqual((info["w"], info["h"]), (64, 96))
        return meta.settings(info)

    def test_own_settings_survive(self):
        made = normalize({"prompt": "夕焼け, 1girl", "seed": 7, "loras": [{"id": "x", "name": "n", "weight": 0.5}]})
        got = self.read({"parameters": meta.to_a1111(made, "anima-q4.gguf", "1.2"), meta.OWN: json.dumps(made)})
        self.assertTrue(got.pop("own"))
        self.assertEqual(got, made)

    def test_a1111(self):
        got = self.read({"parameters": "a cat, <lora:foo:0.8>\nNegative prompt: dog\nSteps: 28, Sampler: DPM++ 2M, Schedule type: Karras, CFG scale: 5.5, Seed: 123, Size: 832x1216, Model: x.safetensors"})
        self.assertEqual((got["prompt"], got["negative"], got["steps"], got["seed"], got["cfg"], got["width"]), ("a cat", "dog", 28, 123, 5.5, 832))
        self.assertEqual((got["loras"], got["sampler"], got["model"]), ([{"name": "foo", "weight": 0.8}], "dpm++_2m", "x"))

    def test_comfyui(self):
        graph = {"3": {"class_type": "KSampler", "inputs": {"seed": 5, "steps": 9, "cfg": 1.0, "sampler_name": "euler", "scheduler": "beta", "positive": ["6", 0], "negative": ["7", 0], "model": ["4", 0]}},
                 "4": {"class_type": "UNETLoader", "inputs": {"unet_name": "sub/anima.safetensors"}}, "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "a girl", "clip": ["4", 1]}}, "7": {"class_type": "CLIPTextEncode", "inputs": {"text": "bad"}}}
        got = self.read({"prompt": json.dumps(graph)})
        self.assertEqual((got["prompt"], got["negative"], got["seed"], got["steps"], got["model"]), ("a girl", "bad", 5, 9, "anima"))

    def test_garbage_is_no_settings(self):
        self.assertEqual(self.read({"parameters": "", "prompt": "{", meta.OWN: "[1]"}), {})

    def test_clean_copy(self):
        self.assertEqual(meta.png_with_text(png(text={"parameters": "secret"}), {}), png())
        self.assertNotIn(b"secret", meta.png_with_text(png(text={"parameters": "secret"}), {}))
        self.assertEqual(meta.average_color(png(1, 1)), "0ac81e")


class Requests(unittest.TestCase):
    def test_defaults_and_limits(self):
        p = normalize({"prompt": "x", "width": 833, "height": 1217.0, "unknown": 1})
        self.assertEqual((p["width"], p["height"], p["steps"], p["sampler"]), (832, 1216, 4, "euler"))
        self.assertNotIn("unknown", p)
        for bad in ({"steps": 0}, {"steps": "4"}, {"steps": True}, {"width": 5000}, {"sampler": "nope"}, {"prompt": 5}, {"cfg": float("nan")}, {"sigmas": "1, x"}, {"sigmas": "2, 0"},
                    {"loras": [{"id": "a", "weight": "1"}]}, {"loras": "a"}, {"prompt": "a" * 9000}, {"width": 2048, "height": 2048, "steps": 4, "hires_ratio": 2}):
            with self.assertRaises(ValueError, msg=str(bad)[:60]):
                normalize(bad)
        self.assertEqual(set(FIELDS) - set(p), set())

    def test_two_stages(self):
        of = lambda **k: first_pass(normalize(k))  # noqa: E731
        self.assertEqual(of(width=832, height=1216), (416, 608))
        self.assertIsNone(of(width=512, height=512))
        self.assertIsNone(of(width=832, height=1216, hires="off"))
        self.assertIsNone(of(width=832, height=1216, init="a.png"))
        w, h = of(width=640, height=960)
        self.assertGreaterEqual(w * h, 240_000)

    def test_wildcards(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "hair.txt").write_text("# comment\nred hair\nred hair\n")
            Path(d).parent.joinpath("outside.txt").write_text("secret")
            text = expand("{a|b}, __hair__, __none__, __../outside__, {x}", random.Random(1), Path(d))
            Path(d).parent.joinpath("outside.txt").unlink()
        self.assertRegex(text, r"^[ab], red hair, __none__, __\.\./outside__, \{x\}$")
        self.assertEqual(expand("{a|{b|c}}", random.Random(3), Path("/nonexistent")), expand("{a|{b|c}}", random.Random(3), Path("/nonexistent")))


class Library(Folder):
    def setUp(self):
        super().setUp()
        (self.dir / "outputs").mkdir()
        self.app = server.App(self.dir)
        self.lib = self.app.library

    def tearDown(self):
        self.lib.close()
        super().tearDown()

    def put(self, name, **text):
        path = self.dir / "outputs" / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(png(text={"parameters": text.get("prompt", name) + "\nSteps: 4, Seed: 1"}))
        old = time.time_ns() - 10 ** 10 + len(name) * 1000 + sum(name.encode())
        os.utime(path, ns=(old, old))
        return path

    def rows(self):
        data = self.lib.rows()
        return {data["shared"]["prompt"] and list(data["shared"]["prompt"])[r[5]]: dict(zip(data["columns"], r)) for r in data["rows"]}

    def test_scan_move_and_forget(self):
        a, _ = self.put("a.png"), self.put("sub/b.png")
        (self.dir / "outputs" / "broken.png").write_bytes(b"no")
        self.assertEqual((self.lib.scan(), self.lib.scan()), (2, 0))
        uid = self.rows()["a.png"]["uid"]
        self.lib.set_fav([uid], True)
        a.rename(a.with_name("c.png"))
        self.assertEqual(self.lib.scan(), 1)
        self.assertEqual((self.rows()["a.png"]["uid"], self.rows()["a.png"]["fav"]), (uid, 1))
        rev = self.lib.rev
        a.with_name("c.png").unlink()
        self.lib.scan(full=False)
        self.assertEqual((self.lib.rows(rev)["gone"], len(self.rows())), ([uid], 1))

    def test_a_copy_without_dates_keeps_favourites(self):
        path = self.put("a.png")
        self.lib.scan()
        old = self.rows()["a.png"]
        self.lib.set_fav([old["uid"]], True)
        album = self.lib.album("create", [old["uid"]], name="x")
        os.utime(path, ns=(2 * 10 ** 18, 2 * 10 ** 18))  # as after cp -r
        self.assertEqual((self.lib.scan(), self.lib.scan()), (1, 0))
        new = self.rows()["a.png"]
        self.assertEqual((new["uid"], new["fav"], new["created"], new["albums"]), (old["uid"], 1, old["created"], [album]))
        self.put("a.png", prompt="another picture")
        self.lib.scan()
        new = self.rows()["another picture"]
        self.assertEqual((new["uid"] == old["uid"], new["fav"], new["albums"]), (False, 0, 0))

    def test_quick_scan_sees_new_and_deleted_folders(self):
        self.put("a.png")
        self.assertEqual((self.lib.scan(), self.lib.scan(full=False)), (1, 0))
        self.put("new/b.png")
        self.assertEqual((self.lib.scan(full=False), self.lib.scan(full=False)), (1, 0))
        self.put("new/c.png")
        self.assertEqual((self.lib.scan(full=False), sorted(self.rows())), (1, ["a.png", "new/b.png", "new/c.png"]))
        import shutil
        shutil.rmtree(self.dir / "outputs" / "new")
        self.assertEqual((self.lib.scan(full=False), list(self.rows())), (2, ["a.png"]))

    def test_two_changes_with_the_same_date(self):
        folder, now = self.dir / "outputs", time.time_ns()
        self.put("a.png")
        os.utime(folder, ns=(now, now))
        self.assertEqual(self.lib.scan(), 1)
        self.put("b.png")
        os.utime(folder, ns=(now, now))  # as on a disk, or with a kernel, that keeps coarse dates
        self.assertEqual(self.lib.scan(full=False), 1)
        os.utime(folder, ns=(now - 10 ** 10, now - 10 ** 10))
        self.assertEqual((self.lib.scan(full=False), self.lib._dirs[str(folder)]), (0, now - 10 ** 10))  # and then it rests

    def test_a_missing_drive_keeps_its_pictures(self):
        extra = self.dir / "drive"
        extra.mkdir()
        (extra / "x.png").write_bytes(png(text={"parameters": "far\nSteps: 1, Seed: 1"}))
        self.app.config.values["library_dirs"] = [str(extra)]
        self.lib.scan()
        extra.rename(self.dir / "unplugged")
        self.lib.scan()
        self.assertIn("far", self.rows())

    def test_trash(self):
        path = self.put("a.png")
        self.lib.scan()
        uid = self.rows()["a.png"]["uid"]
        self.assertEqual(self.lib.purge([uid]), 0)  # only from the trash
        self.assertTrue(path.exists())
        self.assertEqual(self.lib.trash([uid]), [uid])
        self.assertFalse(path.exists())
        self.assertEqual(self.lib.scan(), 0)
        self.put("a.png", prompt="newer")            # its old place is taken
        self.lib.restore([uid])
        self.assertTrue(path.with_name("a-r.png").exists())
        self.lib.trash([uid])
        self.assertEqual(self.lib.purge([uid]), 1)
        self.assertEqual(list((self.dir / "webui" / "trash").iterdir()), [])
        self.assertTrue(path.exists())

    def test_trash_missing_and_restore_missing_are_not_reported_as_done(self):
        a = self.put("a.png")
        self.lib.scan()
        uid = self.rows()["a.png"]["uid"]
        self.lib.set_fav([uid], True)
        a.rename(a.with_name("held.png"))
        self.assertEqual(self.lib.trash([uid]), [])
        self.assertIsNone(self.rows()["a.png"]["trashed"])
        a.with_name("held.png").rename(a)
        self.assertEqual(self.lib.trash([uid]), [uid])
        trash = self.lib.path(uid)
        trash.rename(trash.with_suffix(".hold"))
        self.assertEqual(self.lib.restore([uid]), [])
        self.assertIsNotNone(self.rows()["a.png"]["trashed"])
        self.assertFalse(a.exists())
        trash.with_suffix(".hold").rename(trash)
        self.assertEqual(self.lib.restore([uid]), [uid])
        self.assertEqual(self.rows()["a.png"]["fav"], 1)

    def test_partial_trash_failure_keeps_completed_move(self):
        a, b = self.put("a.png"), self.put("b.png")
        self.lib.scan()
        auid, buid = (self.rows()[name]["uid"] for name in ("a.png", "b.png"))
        import shutil
        real_move = shutil.move

        def move(source, target):
            if source == b:
                raise PermissionError("temporarily inaccessible")
            return real_move(source, target)

        with patch("app.library.shutil.move", side_effect=move):
            self.assertEqual(self.lib.trash([auid, buid]), [auid])
        self.assertFalse(a.exists())
        self.assertTrue(b.exists())
        self.assertIsNotNone(self.rows()["a.png"]["trashed"])
        self.assertIsNone(self.rows()["b.png"]["trashed"])
        self.assertTrue(self.lib.path(auid).is_file())
        self.assertEqual(self.lib.restore([auid]), [auid])
        self.assertTrue(a.exists())

    def test_partial_restore_failure_keeps_completed_move(self):
        a, b = self.put("a.png"), self.put("b.png")
        self.lib.scan()
        auid, buid = (self.rows()[name]["uid"] for name in ("a.png", "b.png"))
        self.lib.trash([auid, buid])
        import shutil
        real_move = shutil.move

        def move(source, target):
            if target == b:
                raise PermissionError("temporarily inaccessible")
            return real_move(source, target)

        with patch("app.library.shutil.move", side_effect=move):
            self.assertEqual(self.lib.restore([auid, buid]), [auid])
        self.assertTrue(a.exists())
        self.assertFalse(b.exists())
        self.assertIsNone(self.rows()["a.png"]["trashed"])
        self.assertIsNotNone(self.rows()["b.png"]["trashed"])
        self.assertTrue(self.lib.path(buid).is_file())
        self.assertEqual(self.lib.restore([buid]), [buid])

    def test_albums(self):
        self.put("a.png")
        self.lib.scan()
        uid = self.rows()["a.png"]["uid"]
        album = self.lib.album("create", [uid], name=" 夜 ")
        self.assertEqual(self.lib.rows()["albums"], [{"id": album, "name": "夜"}])
        self.assertEqual(self.rows()["a.png"]["albums"], [album])
        with self.assertRaises(ValueError):
            self.lib.album("create", [], name="  ")
        self.lib.album("delete", [], album)
        self.assertEqual((self.rows()["a.png"]["albums"], self.lib.rows()["albums"]), (0, []))

    def test_loras_in_two_formats_and_a_link_in_a_circle(self):
        extra = self.dir / "comfy"
        extra.mkdir()
        lora(extra / "hero.safetensors", COMFY, md={"ss_tag_frequency": json.dumps({"a": {"hero_x": 20, "solo": 19, "1girl": 20}}), "ss_network_dim": "4"})
        (extra / "loop").symlink_to(extra)
        (extra / "other.safetensors").write_bytes(b"not one")
        self.app.config.values["lora_dirs"] = [str(extra)]
        item, = [x for x in self.app.loras.scan() if x["name"] == "hero"]
        self.assertEqual((item["trigger"], item["format"], item["rank"]), ("hero_x", "comfyui", "4"))
        path, converted = self.app.loras.ready(self.app.loras.items[item["id"]])
        self.assertEqual((path, converted, self.app.loras.ready(self.app.loras.items[item["id"]])[1]), ("converted/hero.safetensors", True, False))
        self.assertEqual(len([x for x in self.app.loras.scan() if x["id"] == item["id"]]), 1)
        self.assertEqual(self.app.loras.find("hero")["id"], item["id"])
        lora(extra / "ready.safetensors", SDCPP, seed=5)  # readable as it is, but outside the engine's folder
        self.app.loras.scan()
        path, converted = self.app.loras.ready(self.app.loras.find("ready"))
        self.assertTrue((self.dir / "loras" / path).is_file() and path.startswith("converted/") and not converted)

    def test_settings(self):
        c = self.app.config
        for bad in ({"threads": -1}, {"preview": "x"}, {"model": "../x"}, {"library_dirs": ["relative"]}, {"library_dirs": ["/nonexistent"]}, {"nope": 1}, {"embed": 1}):
            with self.assertRaises(ValueError, msg=str(bad)):
                c.update(bad)
        c.update({"threads": 4, "preview": "tae"})
        self.assertEqual(json.loads((self.dir / "webui" / "settings.json").read_text()), {"threads": 4, "preview": "tae"})


class Http(Folder):
    """The guards of the server, over a real connection."""

    def talk(self, *requests, token=None):
        async def run():
            app = server.App(self.dir, token)
            srv = await app.server.listen("127.0.0.1", 0)
            port = srv.sockets[0].getsockname()[1]
            out = []
            for method, path, headers, body in requests:
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                lines = {"Host": f"127.0.0.1:{port}", "Connection": "close", **headers}
                if body is not None:
                    lines["Content-Length"] = str(len(body))
                writer.write((f"{method} {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in lines.items()) + "\r\n").encode() + (body or b""))
                raw = await asyncio.wait_for(reader.read(), 5)
                head, _, rest = raw.partition(b"\r\n\r\n")
                out.append((int(head.split(b" ")[1]), head.decode("latin-1"), rest))
                writer.close()
            srv.close()
            await app.engine.close()
            app.library.close()
            return out
        return asyncio.run(run())

    def test_page_and_files(self):
        (self.dir / "outputs").mkdir()
        (self.dir / "outputs" / "a.png").write_bytes(png())
        lib = server.App(self.dir)
        lib.library.scan()
        uid = lib.library.rows()["rows"][0][0]
        lib.library.close()
        page, gz, whole, part, gone, up = self.talk(
            ("GET", "/", {}, None), ("GET", "/app.css", {"Accept-Encoding": "gzip"}, None), ("GET", f"/img/{uid}", {}, None),
            ("GET", f"/img/{uid}", {"Range": "bytes=0-7"}, None), ("GET", "/img/000000000000", {}, None), ("GET", "/../server.py", {}, None))
        self.assertEqual((page[0], gone[0], up[0]), (200, 404, 404))
        self.assertIn("Content-Security-Policy", page[1])
        self.assertIn("Content-Encoding: gzip", gz[1])
        self.assertEqual((whole[0], whole[2]), (200, png()))
        self.assertEqual((part[0], part[2]), (206, meta.PNG))

    def test_other_sites_are_kept_out(self):
        post = {"X-Anima": "1"}
        codes = [r[0] for r in self.talk(
            ("GET", "/api/state", {"Host": "evil.example"}, None), ("POST", "/api/scan", {}, b"{}"), ("POST", "/api/scan", {**post, "Origin": "http://evil.example"}, b"{}"),
            ("POST", "/api/scan", post, b"{}"), ("POST", "/api/settings", post, b"[1]"), ("POST", "/api/settings", post, b'{"threads": 9999}'), ("POST", "/api/upload/ref", post, b"not a picture"), ("GET", "/api/scan", {}, None))]
        self.assertEqual(codes, [403, 403, 403, 200, 400, 400, 415, 405])

    def test_estimate(self):
        def ask(params):
            return "POST", "/api/estimate", {"X-Anima": "1"}, json.dumps({"params": params}).encode()
        wide = {"width": 832, "height": 1216}
        self.assertEqual(json.loads(self.talk(ask([wide]))[0][2]), {"seconds": [None]})
        app = server.App(self.dir)
        Computer(app.queue.timing).draw(**wide)
        app.library.close()
        good, bad = self.talk(ask([wide, {**wide, "steps": 8}, {**wide, "steps": 0}, {"width": "x"}]), ask("x"))
        seconds = json.loads(good[2])["seconds"]
        self.assertLess(seconds[0], seconds[1])
        self.assertEqual((seconds[2:], bad[0]), ([None, None], 400))

    def test_token(self):
        ok, cookie, wrong, none = self.talk(
            ("GET", "/?token=s3cret", {"Host": "192.168.0.9:7860"}, None), ("GET", "/api/loras", {"Host": "192.168.0.9:7860", "Cookie": "anima=s3cret"}, None),
            ("GET", "/api/loras", {"Host": "192.168.0.9:7860", "Cookie": "anima=nope"}, None), ("GET", "/", {"Host": "192.168.0.9:7860"}, None), token="s3cret")
        self.assertEqual([r[0] for r in (ok, cookie, wrong, none)], [303, 200, 403, 403])
        self.assertIn("HttpOnly; SameSite=Strict", ok[1])

    def test_uploads(self):
        post = {"X-Anima": "1", "X-Name": "..%2F..%2Fmy lora.safetensors"}
        lora(self.dir / "src", COMFY)
        one, twice, bad, named = self.talk(
            ("POST", "/api/upload/lora", post, (self.dir / "src").read_bytes()), ("POST", "/api/upload/lora", post, (self.dir / "src").read_bytes()),
            ("POST", "/api/upload/lora", post, b"x" * 100), ("POST", "/api/upload/ref", post, png(text={"parameters": "secret"})))
        self.assertEqual([r[0] for r in (one, twice, bad, named)], [200, 200, 415, 200])
        self.assertEqual([p.name for p in (self.dir / "loras").iterdir()], ["my lora.safetensors"])
        name = json.loads(named[2])["name"]
        self.assertRegex(name, r"^[0-9a-f]{12}\.png$")
        self.assertEqual((self.dir / "refs" / name).read_bytes(), png())


class Drawing(Folder):
    """The whole way of a picture, with programs in place of sd-server and sd-cli that draw nothing."""
    SERVER = """#!{python}
import base64, json, socketserver, sys
from http.server import BaseHTTPRequestHandler


class Handler(BaseHTTPRequestHandler):
    def answer(self, status, value):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.answer(202, {{"id": "1"}})

    def do_GET(self):
        self.answer(200, {{"status": "completed", "result": {{"images": [{{"b64_json": "{picture}"}}]}}}})

    def log_message(self, *args):
        pass


socketserver.UnixStreamServer(sys.argv[sys.argv.index("--listen-ip") + 1], Handler).serve_forever()
"""

    def install(self, release):
        """What install.sh does."""
        folder = self.dir / "bin-lowmem"
        folder.mkdir(exist_ok=True)
        (folder / ".sd-tag").write_text(release + "\n")
        for name, text in (("sd-server", self.SERVER.format(python=sys.executable, picture=base64.b64encode(png()).decode())), ("sd-cli", "#!/bin/sh\n")):
            (folder / name).write_text(text)
            (folder / name).chmod(0o755)

    def test_a_new_release_draws_the_next_picture(self):
        async def run():
            app = server.App(self.dir)
            worker = asyncio.ensure_future(app.queue.run())
            engines, wanted = [], normalize({"prompt": "x"})

            async def draw():
                n = len(app.library.rows()["rows"])
                known = app.queue.timing.total(wanted) is not None
                app.queue.submit({"prompt": "x", "seed": n})
                for _ in range(500):
                    if len(app.library.rows()["rows"]) > n and not app.queue.current:
                        break
                    await asyncio.sleep(0.01)
                engines.append((app.engine.proc and app.engine.proc.pid, known))
            try:
                self.install("one")
                await draw()
                await draw()
                self.install("two")
                await draw()
                await draw()
                while app.thumbs.workers:
                    await asyncio.sleep(0.01)
            finally:
                worker.cancel()
                await app.engine.close()
                app.library.close()
            return engines
        pids, known = zip(*asyncio.run(run()))
        self.assertTrue(pids[0] == pids[1] != pids[2] == pids[3] and all(pids), pids)
        self.assertEqual(known, (False, True, False, True))  # how long it takes is measured anew, too
        made = sorted((self.dir / "outputs").rglob("*.png"))
        self.assertEqual([meta.settings(meta.read(f))["seed"] for f in made], [0, 1, 2, 3])


class Computer:
    """One that does not exist: draws in no time and reports its steps as sd-server does.

    A run of the model takes power * megapixels ** curve seconds, the finish decode seconds for every megapixel."""

    def __init__(self, timing, power=9.0, curve=1.15, decode=3.0, start=0.5, disk=0.0, noise=0.03, tiles=0):
        self.timing, self.power, self.curve, self.decode, self.start, self.disk = timing, power, curve, decode, start, disk
        self.noise, self.tiles, self.rng, self.cold, self.slower = noise, tiles, random.Random(4), True, 1.0

    def draw(self, look=0.12, whole=True, **settings):
        """Returns (seconds it took, seconds promised beforehand, [(seconds shown to be left, seconds really left), ...])."""
        p = normalize({"prompt": "x", **settings})
        tiled = bool(self.tiles)
        promised, clock = self.timing.total(p, tiled), self.timing.clock(p, 0.0, cold=self.cold, tiled=tiled)
        t, reports = self.start if self.cold else 0.05, []

        def takes(seconds):
            return seconds * self.slower * (1 + self.rng.uniform(-self.noise, self.noise))
        for n, stage in enumerate(clock.stages, 1):
            reports.append((t, "preparing", n, None, None))
            for i, (_, size, _) in enumerate(stage, 1):
                t += takes(self.power * size ** self.curve * (1.25 if p["loras"] else 1)) + (self.disk if self.cold else 0)
                self.cold = False
                reports.append((t, "sampling", n, i, len(stage)))
        reports.append((t, "vae_decode", n, None, None))
        finish = takes(self.decode * p["width"] * p["height"] / 1e6)
        for i in range(self.tiles):
            t += finish / self.tiles
            reports.append((t, "tiling", n, i + 1, self.tiles))
        end = t if self.tiles else t + finish
        shown, k, number = [], 0, clock.time(0.0)
        at = now = look
        while now < end:
            while k < len(reports) and reports[k][0] <= now:
                k += 1
            if k:
                _, what, n, done, count = reports[k - 1]
                clock.see({"stage": what, "pass": n, "completed": done, "total": count}, now - look / 2)
                number, at = clock.time(now), now
            for later in (0, look / 2):  # the page counts on between two looks
                if number and now + later < end:
                    shown.append((left(number[0] + now + later - at, *number[1:]), end - now - later))
            now += look
        clock.learn(end, whole)
        return end, promised, shown


def off(drawn) -> float:
    """How far the number shown was from the truth, on average, as a share of the whole time."""
    end, _, shown = drawn
    return sum(abs(a - b) for a, b in shown) / len(shown) / end


class Times(Folder):
    """The time left: it has to be right on computers that are nothing like the one it was written on."""
    WIDE, SMALL = {"width": 832, "height": 1216}, {"width": 512, "height": 512}
    LORA = {"loras": [{"id": "a", "name": "a", "weight": 1}]}

    def setUp(self):
        super().setUp()
        self.config = server.cfg.Config(self.dir)
        self.library = server.Library(self.config)
        self.timing = Timing(self.library, self.config)

    def tearDown(self):
        self.library.close()
        super().tearDown()

    def test_every_computer(self):
        for name, how in {"fast": {"power": 0.9, "decode": 0.3}, "slow": {"power": 40, "decode": 15, "start": 6}, "as here": {"power": 2.9, "decode": 0.8},
                          "large pictures are hard": {"curve": 1.5}, "and easy": {"curve": 1.0}, "a slow finish": {"decode": 15}, "a quick one": {"decode": 0.4},
                          "a slow disk": {"disk": 15}, "uneven": {"noise": 0.2}}.items():
            with self.subTest(name):
                self.timing.known = []
                pc = Computer(self.timing, **how)
                end, promised, shown = pc.draw(**self.WIDE)
                self.assertIsNone(promised)
                self.assertGreater(end - shown[0][1], end * 0.05)  # no number before there is something to go by
                pc.draw(**self.WIDE)
                for settings in (self.WIDE, self.SMALL, {**self.WIDE, "steps": 12}, {**self.WIDE, **self.LORA}, {**self.WIDE, **self.LORA}, self.WIDE):
                    drawn = pc.draw(**settings)
                    self.assertLess(abs(drawn[1] / drawn[0] - 1), 0.25, settings)
                    self.assertLess(off(drawn), 0.12, settings)
                self.assertLess(abs(drawn[1] / drawn[0] - 1), 0.12)

    def test_the_finish_is_learned_though_the_last_step_is_never_seen(self):
        # the engine goes from the last step to the finish between two looks: once, nothing was learned from that,
        # and a made-up 17 seconds were promised for it ever after
        pc = Computer(self.timing, power=2.9, decode=0.8)
        for _ in range(3):
            end, promised, shown = pc.draw(**self.WIDE, **self.LORA)
        self.assertLess(abs(promised - end), 0.5)
        self.assertLess(max(abs(a - b) for a, b in shown), 1.0)
        rate = {e[0]: e[4] for e in self.timing.known if e[0] == "end"}
        self.assertAlmostEqual(rate["end"], 0.8, delta=0.15)

    def test_slower_all_at_once(self):
        pc = Computer(self.timing)
        for _ in range(3):
            pc.draw(**self.WIDE)
        pc.slower = 2.0  # a laptop goes from its charger to the battery
        first, second, third = (pc.draw(**self.WIDE, steps=8) for _ in range(3))
        self.assertLess(off(first), 0.3)  # put right while it is drawn
        self.assertLess(abs(second[1] / second[0] - 1), 0.2)
        self.assertLess(abs(third[1] / third[0] - 1), 0.1)
        self.assertLess(abs(pc.draw(**self.SMALL)[1] / pc.draw(**self.SMALL)[0] - 1), 0.25)  # what was not drawn since, too

    def test_other_settings_are_measured_anew(self):
        pc = Computer(self.timing)
        for _ in range(2):
            pc.draw(**self.WIDE)
        before = self.timing.total(normalize({"prompt": "x", **self.WIDE}))
        self.config.values["threads"] = 2
        pc.power, pc.decode = 60, 20
        end, promised, shown = pc.draw(**self.WIDE)
        self.assertIsNone(promised)
        self.assertLess(abs(shown[-1][0] - shown[-1][1]), end * 0.05)
        self.assertLess(abs(self.timing.total(normalize({"prompt": "x", **self.WIDE})) / end - 1), 0.1)
        self.config.values["threads"] = 0
        self.assertAlmostEqual(self.timing.total(normalize({"prompt": "x", **self.WIDE})), before)

    def test_kept_for_this_computer_only(self):
        Computer(self.timing).draw(**self.WIDE)
        again = Timing(self.library, self.config)
        p = normalize({"prompt": "x", **self.WIDE})
        self.assertAlmostEqual(again.total(p), self.timing.total(p), places=2)
        self.library.set_kv("timing", {**self.library.kv("timing"), "computer": 1})
        self.assertIsNone(Timing(self.library, self.config).total(p))

    def test_a_disk_that_has_to_be_read(self):
        pc = Computer(self.timing)
        for _ in range(3):
            end = pc.draw(**self.SMALL)[0]
        pc.cold, pc.disk = True, 30.0
        self.assertGreater(pc.draw(**self.SMALL)[0], 30)
        self.assertLess(abs(pc.draw(**self.SMALL)[1] / end - 1), 0.1)
        pc.cold = True
        pc.draw(**self.SMALL, steps=1)  # nothing but the first step: it is left out
        self.assertLess(abs(pc.draw(**self.SMALL)[1] / end - 1), 0.1)

    def test_a_finish_in_tiles(self):
        self.config.values["decoder"] = "vae"
        pc = Computer(self.timing, power=2.9, decode=45, tiles=40)
        first, second = pc.draw(**self.WIDE), pc.draw(**self.WIDE)
        self.assertLess(off(first), 0.3)
        self.assertLess(off(second), 0.05)
        clock = self.timing.clock(normalize({"prompt": "x", **self.WIDE}))
        self.assertEqual(clock.see({"stage": "tiling", "pass": 2, "completed": 12, "total": 40}, 9.0), ("decode", 2, 12, 40))

    def test_cancelled(self):
        pc = Computer(self.timing)
        pc.draw(**self.WIDE)
        clock = self.timing.clock(normalize({"prompt": "x", **self.WIDE, "steps": 12}), 0.0)
        for i in range(1, 5):
            clock.see({"stage": "sampling", "pass": 1, "completed": i, "total": 12}, i * 4.0)
        known = len(self.timing.known)
        clock.learn(17.0, whole=False)
        self.assertEqual(len(self.timing.known), known)
        small = next(e for e in self.timing.known if e[0] == "step" and e[3] < 0.3)
        self.assertAlmostEqual(small[4] * small[3] * (1 + small[3] / 3), 4.0, delta=0.8)  # the four steps count

    def test_work_of_the_steps(self):
        def units(**settings):
            stages = self.timing.steps(normalize({"prompt": "x", **settings}))
            return [[round(u / stage[0][2], 2) for _, _, u in stage] for stage in stages]
        self.assertEqual(units(**self.SMALL), [[1, 1, 1, 1]])
        self.assertEqual(units(**self.SMALL, sampler="heun"), [[1, 1, 1, 0.5]])  # the last step runs the model once
        self.assertEqual(units(**self.SMALL, sampler="dpm++2s_a"), [[1, 2, 2, 1]])
        self.assertEqual([len(s) for s in units(**self.WIDE, steps=12, hires_steps=2)], [12, 2])
        self.assertEqual(units(**self.SMALL, sigmas="1.0, 0.6, 0.2, 0"), [[1, 1, 1]])

    def test_any_report_at_any_time(self):
        rng = random.Random(3)
        for _ in range(300):
            p = normalize({"prompt": "x", **rng.choice((self.WIDE, self.SMALL)), "steps": rng.randint(1, 5), "hires_steps": rng.randint(1, 3)})
            clock, now = self.timing.clock(p, 0.0, cold=rng.random() < 0.5), 0.0
            for _ in range(rng.randint(0, 12)):
                now += rng.random()
                count = rng.choice((None, 0, 1, 4, 7, 64))
                clock.see({"stage": rng.choice(("waiting", "loading", "preparing", "sampling", "vae_encode", "vae_decode", "tiling", "encoding", "news")),
                           "pass": rng.choice((None, 0, 1, 2, 3)), "completed": count and rng.randint(0, count), "total": count}, now)
                number = clock.time(now)
                self.assertTrue(number is None or left(*number) >= 0)
            clock.learn(now, rng.random() < 0.7)
            clock.time(now + 0.1)
        self.assertTrue(all(0 < e[4] < 1e4 for e in self.timing.known))
        self.assertLessEqual(len(self.timing.known), 80)

    def test_fast_mode(self):
        # fast_available requires .sd-tag >= anima-lowmem-8 and steppe-wan21.safetensors
        c = self.config
        self.assertFalse(c.fast_available)
        c.bin.mkdir(parents=True, exist_ok=True)
        (c.bin / ".sd-tag").write_text("anima-lowmem-7\n")
        (c.home / "steppe-wan21.safetensors").write_bytes(b"steppe")
        self.assertFalse(c.fast_available)
        (c.bin / ".sd-tag").write_text("anima-lowmem-8\n")
        self.assertTrue(c.fast_available)
        # normalize & request: fast omits hires and keeps target width/height
        p = normalize({"prompt": "1girl", "width": 832, "height": 1216, "fast": True, "face_fix": False})
        self.assertTrue(p["fast"])
        self.assertFalse(p["face_fix"])
        self.assertIsNone(first_pass(p))
        app = server.App(self.dir)
        self.assertTrue(app.state()["fast"])
        # a running engine must start again when Steppe appears: it reads the list of allowed files only at its start
        key = app.engine._key(None)
        (c.home / "steppe-wan21.safetensors").rename(c.home / "away")
        self.assertNotEqual(app.engine._key(None), key)
        (c.home / "away").rename(c.home / "steppe-wan21.safetensors")
        req = asyncio.run(app.queue.request(p))
        self.assertNotIn("hires", req)
        self.assertEqual((req["width"], req["height"], req["fast"], req["face_fix"]), (832, 1216, True, False))
        # timing: fast mode is 1 stage and estimated faster than normal 2-stage
        pc = Computer(self.timing)
        pc.draw(**self.WIDE)
        t_normal = self.timing.total(normalize({"prompt": "x", **self.WIDE}))
        t_fast = self.timing.total(normalize({"prompt": "x", **self.WIDE, "fast": True}))
        self.assertEqual(len(self.timing.steps(p)), 1)
        self.assertIsNotNone(t_fast)
        self.assertLess(t_fast, t_normal)
        # B1: small picture with fast=True respects user hires settings
        p_small_off = normalize({"prompt": "1girl", "width": 768, "height": 1024, "fast": True, "hires": "off"})
        req_small_off = asyncio.run(app.queue.request(p_small_off))
        self.assertNotIn("fast", req_small_off)
        self.assertNotIn("hires", req_small_off)
        p_small_2 = normalize({"prompt": "1girl", "width": 768, "height": 1024, "fast": True, "hires": "auto", "hires_steps": 2})
        req_small_2 = asyncio.run(app.queue.request(p_small_2))
        self.assertNotIn("fast", req_small_2)
        self.assertEqual(len(req_small_2["hires"]["custom_sigmas"]), 3)
        # B2: 1008x1008 aligns to 1024x1024 in queue/request; 464x2032 aligns to 480x2048 (>= 980k -> fast)
        p_1008 = normalize({"prompt": "1girl", "width": 1008, "height": 1008, "fast": True})
        req_1008 = asyncio.run(app.queue.request(p_1008))
        self.assertEqual((req_1008["width"], req_1008["height"], req_1008["fast"]), (1024, 1024, True))
        p_464 = normalize({"prompt": "1girl", "width": 464, "height": 2032, "fast": True})
        req_464 = asyncio.run(app.queue.request(p_464))
        self.assertEqual((req_464["width"], req_464["height"], req_464["fast"]), (480, 2048, True))
        # C4: tiling preserves fast finish tag
        clk = self.timing.clock(p)
        clk._tile(1, 4, 1.0)
        self.assertEqual(clk.finish, [self.config["decoder"], True, True])
        # D1: _save strips fast/face_fix when fast_active is False (e.g. 768x1024), keeps fast when True (832x1216)
        from app.jobs import Job
        (self.dir / "outputs").mkdir(exist_ok=True)
        asyncio.run(app.queue._save(Job(p_small_off, "b1", "", False), png(768, 1024), 1.0))
        asyncio.run(app.queue._save(Job(p, "b2", "", False), png(832, 1216), 1.0))
        rows = app.library.rows()
        cols = rows["columns"]
        saved = {dict(zip(cols, r))["w"]: meta.settings(meta.read(app.library.path(dict(zip(cols, r))["uid"]))) for r in rows["rows"]}
        self.assertNotIn("fast", saved[768])
        self.assertNotIn("face_fix", saved[768])
        self.assertTrue(saved[832].get("fast"))
        self.assertIs(saved[832].get("face_fix"), False)
        app.library.close()


if __name__ == "__main__":
    unittest.main()
