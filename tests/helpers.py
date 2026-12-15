def streams_tu_doan(doan):
    """doan: [(km, giay), ...] -> streams {time, distance(m)} nối tiếp nhau."""
    t, d = [0.0], [0.0]
    for km, giay in doan:
        t.append(t[-1] + giay)
        d.append(d[-1] + km * 1000)
    return {"time": t, "distance": d}
