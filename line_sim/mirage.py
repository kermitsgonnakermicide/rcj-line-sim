from cactus import Mirage


class MirageChooser:
    def __init__(self):
        self.model = Mirage()

    def choose(self, frame_bgr):
        if (len(frame_bgr.shape) != 3 or frame_bgr.shape[2] != 3
                or str(frame_bgr.dtype) != "uint8"):
            raise ValueError("frame_bgr must be a uint8 BGR image")

        objects = self.model.describe(frame_bgr[:, :, ::-1].copy()).get("objects", [])
        black = [obj for obj in objects if _color(obj, "black") and _box(obj)]
        green = [obj for obj in objects if _color(obj, "green") and _box(obj)]
        if len(black) != 1 or not green:
            return None

        line = black[0]["bbox"]
        # Perspective widens the near end of the tape's box. Compare centers,
        # leaving the middle half of the tape box undecided.
        center = (line[0] + line[2]) / 2
        margin = (line[2] - line[0]) / 4
        sides = set()
        for marker in green:
            box = marker["bbox"]
            marker_x = (box[0] + box[2]) / 2
            if marker_x < center - margin:
                sides.add("left")
            elif marker_x > center + margin:
                sides.add("right")
            else:
                return None
        if len(sides) == 2:
            return "u_turn"
        return sides.pop()


def _color(obj, color):
    description = obj.get("description") or {}
    return (color in str(obj.get("name", "")).lower().split()
            or color == str(description.get("color", "")).lower())


def _box(obj):
    box = obj.get("bbox")
    return (isinstance(box, list) and len(box) == 4
            and all(isinstance(n, (int, float)) for n in box)
            and box[0] < box[2] and box[1] < box[3])
