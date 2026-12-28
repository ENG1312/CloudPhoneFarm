from cpf_runtime.metrics import (cpu_percent_between, parse_cpu_stat, parse_df,
                                 parse_meminfo, parse_wm_size)


def test_parse_meminfo():
    text = "MemTotal:        8000000 kB\nMemFree:  100 kB\nMemAvailable:    2000000 kB\n"
    total, avail = parse_meminfo(text)
    assert total == round(8000000 / 1024, 1)
    assert avail == round(2000000 / 1024, 1)
    assert parse_meminfo("garbage") == (None, None)


def test_parse_df_data_mount():
    text = (
        "Filesystem     1K-blocks     Used Available Use% Mounted on\n"
        "/dev/block/dm-5  10485760  2097152   8388608  20% /data\n"
    )
    total, used = parse_df(text)
    assert total == 10240.0
    assert used == 2048.0


def test_parse_wm_size():
    assert parse_wm_size("Physical size: 1080x2400\n") == "1080x2400"
    assert parse_wm_size("nope") is None


def test_cpu_percent_between():
    prev = parse_cpu_stat("cpu  100 0 100 800 0 0 0 0 0 0\n")
    cur = parse_cpu_stat("cpu  150 0 150 900 0 0 0 0 0 0\n")
    assert prev is not None and cur is not None
    # idle delta 100, total delta 200 -> 50% busy
    assert cpu_percent_between(prev, cur) == 50.0
    assert cpu_percent_between(cur, cur) is None
    assert parse_cpu_stat("no cpu line") is None
