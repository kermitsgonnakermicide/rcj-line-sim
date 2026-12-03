from line_sim.contours import ContourFollower


class LineFollower:
    def __init__(self, camera, speed):
        self.follower = ContourFollower(camera, speed)

    def update(self, frame, tick, yaw_rate=None):
        self.dark = frame.max(axis=2) < 86
        wheels = self.follower.wheels(self.dark)
        self.target = self.follower.target
        return wheels


def create_controller(camera, speed):
    return LineFollower(camera, speed)
