"""Local, single-GPU virtual try-on jobs using a fixed male reference photo."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import subprocess
import threading
import time
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from PIL import Image, ImageOps, UnidentifiedImageError

from profiles import profile_id, wardrobe_db

BOTTOMS = {'jeans', 'trousers', 'pants', 'shorts', 'chinos', 'track pants', 'trackpants'}

SUPPORTED = {'tshirts', 't-shirt', 'tshirt', 't-shirts', 'polo', 'polo shirt', 'shirt', 'shirts'}


def normalized_image(raw):
    if not raw or len(raw) > 8_000_000:
        raise HTTPException(422, 'Choose a clothing photo under 8 MB.')
    try:
        with Image.open(io.BytesIO(raw)) as original:
            if original.format not in {'JPEG', 'PNG', 'WEBP'} or original.width * original.height > 24_000_000:
                raise ValueError('Unsupported image')
            if min(original.size) < 40:
                raise ValueError('Image too small')
            size = original.size
            im = ImageOps.exif_transpose(original).convert('RGB')
            im.thumbnail((1024, 1024))
            out = io.BytesIO()
            im.save(out, 'JPEG', quality=95)
            return out.getvalue(), size
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, 'Use a readable JPEG, PNG or WebP clothing photo, at least 40 pixels and under 24 megapixels.') from exc


class GarmentSource(BaseModel):
    model_config = ConfigDict(extra='forbid')
    library_id: int | None = Field(default=None, gt=0)
    wardrobe_id: str | None = Field(default=None, min_length=1, max_length=100)
    image: str | None = Field(default=None, max_length=11_000_000)
    sample: bool = False
    demo: bool = False


class TryOnRequest(GarmentSource):
    bottom: GarmentSource | None = None


class TryOnService:
    def __init__(self, root, runtime):
        self.root = Path(root)
        self.runtime = runtime
        self.assets = Path(__file__).parent / 'assets' / 'tryon'
        self.cache = Path(os.environ.get('AI_CLOSET_TRYON_CACHE', Path.home()/'.cache/ai-closet'))
        self.python = Path(os.environ.get('AI_CLOSET_TRYON_PYTHON', Path.home()/'venvs/ai-closet-tryon/bin/python'))
        self.directory = self.root/'data'/'tryon'
        self.lock = threading.Lock()
        self.current = None
        self.process = None
        self.thread = None
        self.closing = False
        self.jobs = {}
        for path in self.directory.glob('*/job.json'):
            try:
                job = json.loads(path.read_text())
                if re.fullmatch('[a-f0-9]{32}', job.get('id', '')) and path.parent.name == job['id']:
                    if job.get('state') in {'queued','loading','generating'}:
                        job.update(state='failed', error='The website stopped before this preview finished. Please generate again.')
                    self.jobs[job['id']] = job
            except (OSError, ValueError):
                pass

    def installed(self):
        return (self.python.is_file() and (self.cache/'tryon-models.json').is_file()
                and (self.cache/'CatVTON/model/pipeline.py').is_file()
                and (self.assets/'person.png').is_file() and (self.assets/'upper-mask.png').is_file())

    def status(self):
        with self.lock:
            latest = max((j for j in self.jobs.values() if j.get('profile_id','default') == profile_id()), key=lambda j:j.get('created',0), default=None)
            return dict(installed=self.installed(), active=self.current if self.current and self.jobs[self.current].get('profile_id','default') == profile_id() else None,
                latest=dict(latest) if latest else None)

    def _save(self, job):
        path = self.directory/job['id']/'job.json'
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(job, indent=2))
        temp.replace(path)

    def _update(self, job, **fields):
        with self.lock:
            job.update(fields)
            self._save(job)

    def source(self, body, slot='top'):
        allowed = SUPPORTED if slot == 'top' else BOTTOMS
        label = 'shirt' if slot == 'top' else 'bottoms'
        if slot == 'bottom' and (body.sample or body.demo):
            raise HTTPException(422, 'Choose a bottoms photo, not a sample shirt.')
        if sum([body.library_id is not None, body.wardrobe_id is not None, body.image is not None, body.sample, body.demo]) != 1:
            raise HTTPException(422, f'Choose exactly one {label} photo.')
        title = 'Uploaded '+label
        if body.demo:
            raw, title = (self.assets/'demo-jersey.jpg').read_bytes(), 'Demo brown jersey'
        elif body.sample:
            path = self.root/'data/images/sample-white-tshirt.jpg'
            if not path.exists():
                raise HTTPException(404, 'The sample shirt is unavailable.')
            raw, title = path.read_bytes(), 'Sample white T-shirt'
        elif body.library_id is not None:
            path = self.root/'data/fashion.sqlite3'
            if not path.exists():
                raise HTTPException(404, 'The clothing library is unavailable.')
            with sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True) as db:
                row = db.execute('SELECT title,article_type,gender,image_bytes FROM products WHERE id=?', (body.library_id,)).fetchone()
            if not row:
                raise HTTPException(404, 'That clothing item was not found.')
            title, kind, gender, raw = row
            if kind.lower() not in allowed or gender not in {'Men','Unisex'}:
                raise HTTPException(422, 'Choose men’s shirts, polos or T-shirts for the top, or jeans, trousers or shorts for bottoms.')
        elif body.wardrobe_id is not None:
            path = wardrobe_db(self.root/'data/wardrobe.sqlite3')
            if not path.exists():
                raise HTTPException(404, 'The wardrobe is empty.')
            with sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True) as db:
                row = None
                for table in ('wardrobe_items', 'library_wardrobe_items'):
                    if db.execute('SELECT 1 FROM sqlite_master WHERE type=\'table\' AND name=?',(table,)).fetchone():
                        row = db.execute(f'SELECT attributes_json,image_bytes FROM {table} WHERE item_id=?', (body.wardrobe_id,)).fetchone()
                    if row: break
            if not row:
                raise HTTPException(404, 'That wardrobe item was not found.')
            attrs, raw = json.loads(row[0]), row[1]
            if attrs.get('category') != slot or (attrs.get('type') or '').lower() not in allowed:
                raise HTTPException(422, f'Choose a supported {label} item for this slot.')
            title = ' '.join(str(attrs.get(k) or '') for k in ('color','type')).strip()
        else:
            try:
                raw = base64.b64decode(body.image.split(',',1)[-1], validate=True)
            except (ValueError, TypeError) as exc:
                raise HTTPException(422, 'Could not read the uploaded clothing photo.') from exc
        data, size = normalized_image(raw)
        return data, title, size

    def submit(self, body):
        data, title, size = self.source(body)
        bottom = self.source(body.bottom, 'bottom') if body.bottom is not None else None
        return self._enqueue(data, title, size, bottom=bottom)

    def submit_outfit(self, outfit):
        from outfit import Outfit
        outfit = Outfit.model_validate(outfit).model_dump()
        if not (self.cache/'inpainting-base/text_encoder/model.safetensors').is_file():
            raise HTTPException(503, 'Outfit pictures need updated image setup. Run scripts/setup_tryon.py once.')
        data = json.dumps(outfit, sort_keys=True).encode()
        return self._enqueue(data, 'Suggested outfit', (384,512), kind='outfit', outfit=outfit)

    def _enqueue(self, data, title, size, kind='shirt', outfit=None, bottom=None):
        if not self.installed():
            raise HTTPException(503, 'Virtual try-on needs setup. See TRYON_README.md, then restart the website.')
        worker = self.root/'scripts'/('outfit_worker.py' if kind=='outfit' else 'tryon_worker.py')
        worker_version = worker.read_bytes() if worker.exists() else b''
        bottom_digest = hashlib.sha256(bottom[0]).digest() if bottom else b'no-bottom'
        digest = hashlib.sha256(data + bottom_digest + worker_version + (self.assets/'person.png').read_bytes()
            + (self.assets/'upper-mask.png').read_bytes() + (kind+'-v4-768x1024-30-42').encode()).hexdigest()
        with self.lock:
            if self.closing:
                raise HTTPException(503, 'The website is stopping.')
            if self.current:
                raise HTTPException(409, 'A preview is already being generated. Please wait.')
            for job in self.jobs.values():
                if job.get('profile_id','default') == profile_id() and job.get('digest') == digest and job['state'] == 'done' and (self.directory/job['id']/'result.png').is_file():
                    return dict(job, cached=True)
            # The same gate protects chat, Qwen startup/switching and image generation.
            self.runtime.reserve_image_job()
            job = dict(profile_id=profile_id(), id=uuid.uuid4().hex, state='queued', title=title+(' + '+bottom[1] if bottom else ''), created=time.time(),
                digest=digest, kind=kind, outfit=outfit, input_size=list(size), cached=False,
                bottom_title=bottom[1] if bottom else None, bottom_size=list(bottom[2]) if bottom else None,
                output_size=[384,512] if kind=='outfit' else [768,1024],
                warning='Approximate AI outfit illustration. Brand details, colors and fit can differ.' if kind=='outfit' else 'Low-resolution source: the preview may distort the garment. A clear, garment-only photo gives better results.' if min(size)<256 or (bottom and min(bottom[2])<256) else '')
            try:
                directory = self.directory/job['id']
                directory.mkdir(parents=True)
                if kind=='shirt': (directory/'garment.jpg').write_bytes(data)
                if bottom: (directory/'bottom.jpg').write_bytes(bottom[0])
                self.jobs[job['id']] = job
                self.current = job['id']
                self._save(job)
                self.thread = threading.Thread(target=self._work, args=(job,), daemon=True)
                self.thread.start()
                return dict(job)
            except Exception:
                self.current = None
                self.runtime.release_image_job()
                raise

    @staticmethod
    def _kill(proc):
        if proc and proc.poll() is None:
            try: os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError: return
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try: os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError: pass
                proc.wait(timeout=5)

    def _work(self, job):
        started = time.perf_counter()
        directory = self.directory/job['id']
        try:
            self._update(job, state='loading')
            self.runtime._stop()  # Only stops the Qwen child this website owns.
            if self.closing: raise RuntimeError('Preview cancelled because the website is stopping.')
            command = [str(self.python), str(self.root/'scripts'/('outfit_worker.py' if job.get('kind')=='outfit' else 'tryon_worker.py')),
                '--job',str(directory),'--assets',str(self.assets),'--cache',str(self.cache)]
            with (directory/'worker.log').open('w') as log:
                with self.lock:
                    if self.closing: raise RuntimeError('Preview cancelled.')
                    self.process = subprocess.Popen(command, cwd=self.root, stdout=log, stderr=subprocess.STDOUT,
                        start_new_session=True, env=dict(os.environ, HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', PYTHONUNBUFFERED='1'))
                    proc = self.process
                deadline = time.monotonic()+600
                while proc.poll() is None:
                    if self.closing:
                        self._kill(proc)
                        raise RuntimeError('Preview cancelled because the website is stopping.')
                    if time.monotonic()>deadline:
                        self._kill(proc)
                        raise RuntimeError('The preview exceeded 10 minutes. Try again after checking GPU availability.')
                    if job['state']=='loading' and 'MODEL_READY' in (directory/'worker.log').read_text(errors='replace'):
                        self._update(job,state='generating')
                    time.sleep(.5)
                if proc.returncode:
                    text=(directory/'worker.log').read_text(errors='replace')
                    if 'out of memory' in text.lower():
                        raise RuntimeError('Not enough GPU memory. Close other GPU apps, then try again.')
                    raise RuntimeError('The image model could not finish. Check the local try-on worker log for details.')
            with Image.open(directory/'result.png') as im:
                if im.size != tuple(job.get('output_size',[384,512])): raise RuntimeError('The image model returned an invalid image.')
                im.verify()
            metrics=json.loads((directory/'metrics.json').read_text())
            self._update(job, state='done', seconds=round(time.perf_counter()-started,2), metrics=metrics,
                         image_url=f"/api/tryon/jobs/{job['id']}/image")
        except Exception as exc:
            self._kill(self.process)
            self._update(job,state='failed',error=str(exc),seconds=round(time.perf_counter()-started,2))
        finally:
            with self.lock:
                self.process=None
                self.current=None
                self.runtime.release_image_job()

    def shutdown(self):
        with self.lock:
            self.closing=True
            proc=self.process
        self._kill(proc)
        if self.thread: self.thread.join(timeout=40)

    def get(self, job_id):
        if not re.fullmatch('[a-f0-9]{32}',job_id):
            raise HTTPException(404, 'Preview not found.')
        with self.lock:
            if job_id not in self.jobs or self.jobs[job_id].get('profile_id','default') != profile_id(): raise HTTPException(404, 'Preview not found.')
            return dict(self.jobs[job_id])


def create_router(service):
    router=APIRouter(prefix='/api/tryon')
    @router.get('/status')
    def status(): return service.status()
    @router.get('/person')
    def person(): return FileResponse(service.assets/'person.png',media_type='image/png')
    @router.get('/demo')
    def demo(): return FileResponse(service.assets/'demo-jersey.jpg',media_type='image/jpeg')
    @router.post('/jobs')
    def submit(body:TryOnRequest): return service.submit(body)
    @router.get('/jobs/{job_id}')
    def job(job_id:str): return service.get(job_id)
    @router.get('/jobs/{job_id}/image')
    def image(job_id:str):
        job=service.get(job_id)
        if job['state']!='done': raise HTTPException(409,'This preview is not ready.')
        return FileResponse(service.directory/job_id/'result.png',media_type='image/png',filename='ai-closet-preview.png')
    return router
