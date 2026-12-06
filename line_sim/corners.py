from functools import lru_cache

import numpy as np


def pack(mask):
    bits = np.packbits(mask, axis=-1)
    padding = [(0, 0)] * (bits.ndim - 1) + [(0, -bits.shape[-1] % 8)]
    return np.pad(bits, padding).view(np.uint64)


class CornerFit:
    """Match the visible footprint of two tape rays meeting at a vertex."""

    def __init__(self, camera):
        self.x = camera.side[2::6, 2::6].ravel()
        self.y = camera.ahead[2::6, 2::6].ravel()
        self.geometry = self.x.tobytes(), self.y.tobytes(), self.x.dtype, self.y.dtype
        self.models = None
        self.smooth_models = None

    @staticmethod
    @lru_cache(maxsize=4)
    def _tight_arc_bank(x_bytes, y_bytes, x_dtype, y_dtype):
        grid_x, grid_y = np.frombuffer(x_bytes, x_dtype), np.frombuffer(y_bytes, y_dtype)
        # The origin is the tangent point, not a corner vertex. Include a
        # straight approach tangent to the arc and arcs already in progress.
        params = np.stack(np.meshgrid(np.arange(-3.5, 3.6, .5), np.arange(3., 10., .5),
                                      np.arange(-60, 61, 10), (-16, -10, -8, -6, -4, 4, 6, 8, 10, 16),
                                      indexing='ij'), axis=-1).reshape(-1, 4).astype(np.float32)
        banks = []
        for chunk in np.array_split(params, 48):
            x, y, heading, radius = chunk.T[:, :, None]
            a = np.deg2rad(heading)
            dx, dy = grid_x-x, grid_y-y
            along = dx*np.sin(a) + dy*np.cos(a)
            across = dx*np.cos(a) - dy*np.sin(a)
            circle = np.abs(np.hypot(across-radius, along) - np.abs(radius))
            banks.extend((pack(circle < .95), pack(np.where(along < 0, np.abs(across), circle) < .95)))
        models = np.concatenate(banks)
        models.flags.writeable = False
        return models

    @staticmethod
    @lru_cache(maxsize=4)
    def _cached_bank(x_bytes, y_bytes, x_dtype, y_dtype):
        grid_x, grid_y = np.frombuffer(x_bytes, x_dtype), np.frombuffer(y_bytes, y_dtype)
        def grid(xs, ys, headings, turns, curves):
            mesh = np.meshgrid(xs, ys, headings, turns, curves, indexing='ij')
            return np.column_stack([axis.ravel() for axis in mesh]).astype(np.float32)

        xs, ys, headings = np.arange(-2.7, 2.8, .45), np.arange(4.5, 8.8, .25), np.arange(-40, 41, 10)
        straight = grid(xs, ys, headings, np.r_[-160:-74:5, 75:161:5], [0])
        curved = grid(xs, ys, np.arange(-25, 46, 5), [-100, -90, -80, 0], [-.1, -.065])
        parameters = np.concatenate((straight, curved, curved * [-1, 1, -1, -1, -1])).astype(np.float32)
        angle = parameters[:, 2] + parameters[:, 3]
        parameters = parameters[np.abs(angle) < 172]
        banks = []
        for params in np.array_split(parameters, 80):
            x, y, incoming, turn, curve = params.T[:, :, None]
            dx, dy = grid_x - x, grid_y - y
            distance = []
            for a in (incoming + 180, incoming + turn):
                a = np.deg2rad(a)
                along = dx*np.sin(a) + dy*np.cos(a)
                across = dx*np.cos(a) - dy*np.sin(a)
                distance.append(across**2 + np.minimum(along, 0)**2)
            angle = np.deg2rad(incoming)
            along = dx*np.sin(angle) + dy*np.cos(angle)
            across = dx*np.cos(angle) - dy*np.sin(angle)
            radius = 1/np.where(curve != 0, curve, 1)
            circle = (np.hypot(across-radius, along) - np.abs(radius))**2
            distance[0] = np.where(curve != 0, np.where(along <= 0, circle, dx**2 + dy**2), distance[0])
            distance[1] = np.where(turn == 0, circle, distance[1])
            banks.append(pack(np.minimum(*distance) < .95**2))
        models = np.concatenate(banks)
        parameters.flags.writeable = models.flags.writeable = False
        return parameters, models

    def _build(self):
        self.params, self.models = self._cached_bank(*self.geometry)

    def _distinct_arms(self, mask, dx, dy, incoming, turn, curve):
        headings = np.deg2rad([incoming + 180, incoming + turn])[:, None]
        along = np.sin(headings)*dx + np.cos(headings)*dy
        across = np.cos(headings)*dx - np.sin(headings)*dy
        if curve:
            radius = 1/curve
            across[0] = np.hypot(across[0]+radius, along[0]) - abs(radius)
        distance = np.hypot(across, np.minimum(along, 0))
        # Don't count the same pixels as support for both arms of a clipped fold.
        core = (along > 1.) & (along < 3.5) & (distance < .55) & (distance[::-1] > .95)
        supporting = (core & mask).sum(axis=1)
        return np.all(supporting >= np.maximum(8, .7*core.sum(axis=1)))

    def detect(self, dark, steering, *, tight_arcs=False, distinct_arms=False, sharp_first=False):
        # A visible cap separates a fold from a continuous arc or crossing.
        if dark[:5].any() or not dark[-8:].any():
            return None
        if self.models is None:
            self._build()
        mask = dark[2::6, 2::6].ravel()
        mismatch = np.bitwise_count(self.models ^ pack(mask)).sum(axis=1)
        incoming, turn, curve = self.params[:, 2:].T
        smooth = turn == 0
        if sharp_first:
            sharp = self._sharp_fold(mask, mismatch, smooth)
            if sharp is not None:
                return sharp
        corner_error = mismatch[~smooth].min()
        if mismatch[smooth].min() <= corner_error + 3:
            return None
        ranked = mismatch + np.abs(incoming) * np.where(curve == 0, .3, .05)
        ranked[smooth] = np.inf
        if abs(steering) > .28:
            ranked[(np.sign(turn) != np.sign(steering)) | (np.abs(turn) > 115)] = np.inf
        ranked[np.abs(incoming + turn) < 62] = np.inf
        best = np.argpartition(ranked, 12)[:12]
        for index in best[np.argsort(ranked[best])]:
            if not np.isfinite(ranked[index]):
                break
            if mismatch[index] > max(5, mask.sum()*.13):
                continue
            x, y, incoming, turn, curve = self.params[index]
            side = np.sign(turn)
            # The second arm must have actual support away from the incoming ray.
            dx, dy = self.x - x, self.y - y
            cross = dx*np.cos(np.deg2rad(incoming)) - dy*np.sin(np.deg2rad(incoming))
            if np.count_nonzero(mask & (side*cross > 1.15)) >= 8:
                require_arms = distinct_arms or abs(incoming + turn) >= 165
                if require_arms and not self._distinct_arms(mask, dx, dy, incoming, turn, curve):
                    continue
                if tight_arcs:
                    if self.smooth_models is None:
                        self.smooth_models = self._tight_arc_bank(*self.geometry)
                    smooth_error = np.bitwise_count(self.smooth_models ^ pack(mask)).sum(axis=1).min()
                    if smooth_error <= mismatch[index] + 3:
                        return None
                return float(x), float(y), float(incoming + turn)
        return None

    def _sharp_fold(self, mask, mismatch, smooth):
        x, y, incoming, turn, curve = self.params.T
        eligible = (np.abs(turn) >= 100) & (np.abs(incoming + turn) >= 60) & (curve == 0)
        rank = mismatch + .16 * abs(incoming)
        rank[~eligible] = np.inf
        if mismatch[smooth].min() <= rank.min() + 3:
            return None
        best = np.argpartition(rank, 20)[:20]
        for i in best[np.argsort(rank[best])]:
            if mismatch[i] > max(5, mask.sum()*.13):
                continue
            if self._distinct_arms(mask, self.x-x[i], self.y-y[i], incoming[i], turn[i], curve[i]):
                return float(x[i]), float(y[i]), float(incoming[i]+turn[i])
        return None
