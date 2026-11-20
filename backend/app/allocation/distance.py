"""Straight-line (great-circle) distance between points on Earth."""

import math

import numpy as np

EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1, lng1, lat2, lng2):
    """Distance in km between two (lat, lng) points given in degrees."""
    lat1, lng1, lat2, lng2 = map(math.radians, (lat1, lng1, lat2, lng2))
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def distance_matrix_km(student_coords, center_coords):
    """Return an (n_students, n_centers) array of haversine distances in km.

    Each input is a sequence of (lat, lng) pairs. Same formula as haversine_km,
    but computed for every student/center pair at once with numpy.
    """
    students = np.radians(np.asarray(student_coords, dtype=float).reshape(-1, 2))
    centers = np.radians(np.asarray(center_coords, dtype=float).reshape(-1, 2))

    # Broadcasting: students become a column (n, 1) and centers a row (1, m),
    # so every arithmetic step below produces an (n, m) grid of all pairs.
    s_lat = students[:, 0][:, None]
    s_lng = students[:, 1][:, None]
    c_lat = centers[:, 0][None, :]
    c_lng = centers[:, 1][None, :]

    dlat = c_lat - s_lat
    dlng = c_lng - s_lng
    a = np.sin(dlat / 2) ** 2 + np.cos(s_lat) * np.cos(c_lat) * np.sin(dlng / 2) ** 2
    # clip guards against tiny floating-point overshoot above 1.0
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))
