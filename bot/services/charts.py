from io import BytesIO
from threading import Lock

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

plot_lock = Lock()


def attendance_chart(group, days):
    with plot_lock:
        figure = Figure(figsize=(10, 4.8), dpi=140, layout="constrained")
        canvas = FigureCanvasAgg(figure)
        ax = figure.subplots()
        dates, values = zip(*days)
        bars = ax.bar(range(len(days)), values, color="#167D88", width=0.68)
        ax.set_title(f"Посещаемость  ·  {group.code}  /  {group.course_code}",
                     loc="left", fontsize=16, pad=14)
        ax.set_ylim(0, 110)
        ax.yaxis.set_major_formatter(PercentFormatter(100))
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#DFE6EF")
        ax.spines[:].set_visible(False)
        step = max(1, (len(days) + 11) // 12)
        labels = list(range(0, len(days), step))
        ax.set_xticks(labels, [dates[i].strftime("%d.%m.%y") for i in labels], rotation=30)
        if len(days) <= 12:
            ax.bar_label(bars, labels=[f"{v:g}%" for v in values], padding=4)
        buf = BytesIO()
        canvas.print_png(buf)
        return buf.getvalue()
