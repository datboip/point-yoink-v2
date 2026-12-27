# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small orientation calculations shared by Build controls and tests."""

import numpy as np


def bottom_rotation(spots, model_points):
    """Return a proper rotation that points the selected bottom face upward.

    The larger share of model samples determines which side of the selected
    plane contains the part. Return None when the spots do not span a plane.
    """
    pts = np.asarray(spots, float)
    c = pts.mean(axis=0)
    _u, singular, vt = np.linalg.svd(pts - c)
    if singular[1] < 1e-3 * max(singular[0], 1e-9) or singular[1] < 2.0:
        return None
    normal = vt[2] / np.linalg.norm(vt[2])
    sample = np.asarray(model_points, float)
    if ((sample - c) @ normal > 0).sum() < ((sample - c) @ normal < 0).sum():
        normal = -normal
    return _turn_to_up(normal)


def _turn_to_up(direction):
    """The smallest rotation that carries `direction` (unit length) onto +Z."""
    up = np.array([0.0, 0.0, 1.0])
    axis = np.cross(direction, up)
    sine = float(np.linalg.norm(axis))
    cosine = float(direction @ up)
    if sine < 1e-9:
        return np.eye(3) if cosine > 0 else np.diag([1.0, -1.0, -1.0])
    axis /= sine
    skew = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + sine * skew + (1 - cosine) * (skew @ skew)


def front_rotation(view_direction, current_rotation):
    """Turn about world up so the camera's viewing direction points toward +Y."""
    forward = np.asarray(view_direction, float)
    theta = np.pi / 2 - np.arctan2(forward[1], forward[0])
    c, s = np.cos(theta), np.sin(theta)
    turn = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])
    return turn @ np.asarray(current_rotation, float)


def top_rotation(view_direction, current_rotation):
    """Tip the model so the side the camera is looking at becomes its top (the way back to the camera points to +Z).

    The smallest turn that does it, so a front that was already set stays as near as it can.
    """
    forward = np.asarray(view_direction, float)
    return _turn_to_up(-forward / np.linalg.norm(forward)) @ np.asarray(current_rotation, float)


def facing_rotation(view_direction, current_rotation):
    """Turn the model so the side the camera is looking at becomes its front (the camera's viewing direction to +Y),
    by the smallest turn that does it. Unlike front_rotation this may tip the model: it is for a view that looks
    steeply down or up at the side, where turning about world up cannot bring that side to the front."""
    forward = np.asarray(view_direction, float)
    forward = forward / np.linalg.norm(forward)
    if forward[1] < -1 + 1e-9:
        turn = np.diag([-1.0, -1.0, 1.0])                    # looking from the front already: half a turn about up
    else:
        lift = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])      # carries +Y onto +Z
        turn = lift.T @ _turn_to_up(lift @ forward) @ lift
    return turn @ np.asarray(current_rotation, float)


def up_front_rotation(top_side, front_view):
    """The rotation that puts the model's `top_side` direction on +Z and has `front_view` (the way one looks at its
    front) point to +Y as nearly as that allows. Both are directions of the model. None when they are (nearly) one line."""
    z = np.asarray(top_side, float); z = z / np.linalg.norm(z)
    y = np.asarray(front_view, float); y = y - (y @ z) * z
    if np.linalg.norm(y) < 0.05:
        return None
    y /= np.linalg.norm(y)
    return np.stack((np.cross(y, z), y, z))
