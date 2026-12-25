"""0-A で使う 20 種類の見本を、作り物のデータで .gra にする。"""
import common
import os

import numpy as np
import pandas as pd
from PySide6.QtCore import QCoreApplication

from graphica.core.dataset import Dataset
from graphica.models.project import ProjectModel

rng = np.random.default_rng(0)
x = np.linspace(0, 10, 200)
JP = {'family': 'Yu Gothic', 'size': 9}


def ds(name, xs, ys, **kw):
    extra = kw.pop('extra', {})
    kw.setdefault('marker', 'None')
    return Dataset(name, pd.DataFrame({'x': xs, 'y': ys, **extra}), 'x', 'y', **kw)


def project(datasets, settings=None, **kw):
    p = ProjectModel()
    p.datasets = datasets
    p.dataset_group_tree = {'name': '', 'children': [{'dataset': d} for d in datasets]}
    p.all_plot_settings = settings if isinstance(settings, list) else [settings or {}]
    for key, value in kw.items():
        setattr(p, key, value)
    return p


CROP = {'y_autoscale': False, 'y_min': -1, 'y_max': 1, 'x_label': 'Time (s)', 'y_label': 'Signal (V)'}
gx, gy = np.meshgrid(np.linspace(0, 5, 40), np.linspace(0, 5, 40))


def grid(mode):
    d = ds('map', gx.ravel(), gy.ravel(), extra={'z': (np.sin(gx) * np.cos(gy)).ravel()}, data_kind='2d_grid',
           z_col_name='z', map_display_mode=mode)
    return project([d], {'x_autoscale': False, 'x_min': 1, 'x_max': 4, 'y_autoscale': False, 'y_min': 1, 'y_max': 4})


def wave(n=200, phase=0.0, scale=3.0, **kw):
    xs = np.linspace(0, 10, n)
    return ds(kw.pop('name', 'A'), xs, scale * np.sin(xs + phase) + rng.normal(0, .05, n), **kw)


def build():
    yield '01_line', project([wave(), wave(phase=1, name='B', color='#d62728')], CROP)
    yield '02_scatter', project([wave(80, plot_type='Scatter', marker='o', markersize=5)], CROP)
    yield '03_errorbar', project([ds('A', x[::12], np.sin(x[::12]), marker='o', y_err_col_name='e',
                                     extra={'e': np.full(len(x[::12]), .4)})], CROP)
    yield '04_bar', project([ds('A', np.arange(6.0), [1, 3, 2, 5, 4, 2.5], plot_type='Bar')],
                            {'y_autoscale': False, 'y_min': 0, 'y_max': 4})
    yield '05_area', project([wave(plot_type='Area', alpha=.5)], CROP)
    yield '06_gradient_line', project([wave(gradient_enabled=True, gradient_color2='#ff7f0e')], CROP)
    yield '07_gradient_fill', project([wave(plot_type='Area', gradient_enabled=True, gradient_target='fill')], CROP)
    yield '08_two_y_axes', project([wave(), ds('B', x, x ** 2, use_secondary_y=True, color='#2ca02c')],
                                   {**CROP, 'y2_label': 'Second'})
    yield '09_log', project([ds('A', np.logspace(0, 4, 60), np.logspace(0, 4, 60) ** -1.5)], {'x_log': True, 'y_log': True})
    yield '10_dates', project([ds('A', pd.date_range('2026-01-01', periods=200, freq='D'), np.cumsum(rng.normal(size=200)))])
    yield '11_category', project([ds('A', ['ref', 'A-1', 'A-2', 'B-1'], [1.0, 2.2, 1.7, 3.1], plot_type='Bar')])
    yield '12_waterfall', project([wave(phase=i / 2, scale=1, name=f's{i}', waterfall_enabled=True, waterfall_offset_x=.3,
                                        waterfall_offset_y=1.2) for i in range(8)], {'legend_visible': False})
    yield '13_heatmap', grid('heatmap')
    yield '14_contour', grid('heatmap_contour')
    yield '15_translucent', project([wave(alpha=.3, linewidth=6), wave(phase=.5, alpha=.4, linewidth=6, color='#d62728')], CROP)
    yield '16_inset', project([wave()], {**CROP, 'legend_visible': False, 'annotations': [
        {'type': 'inset', 'corner': '右上', 'size': .35, 'zoom_x_range': (4, 5)},
        {'type': 'text', 'text': 'peak', 'xy': (2, .5)}]})
    yield '17_grid_panels', project([wave(subplot_target=i, name=f'p{i}') for i in range(4)], [dict(CROP) for _ in range(4)],
                                    layout_rows=2, layout_cols=2, panel_labels_enabled=True)
    yield '18_free_panels', project([wave(subplot_target=i) for i in range(2)],
                                    [{**CROP, 'free_rect': [.15, .2, .5, .7]}, {'free_rect': [.75, .5, .2, .4]}], layout_mode='free')
    yield '19_japanese_math', project([wave(legend_label='試料 A')], {
        **CROP, 'x_label': '時間 (s)', 'y_label': r'強度 $\mathrm{cm^{-1}}$ と $\sqrt{\alpha/\beta}$',
        'axis_label_font': JP, 'legend_font': JP})
    yield '20_200k_points', project([wave(200_000, linewidth=.5)], CROP)
    yield '21_20k_points', project([wave(20_000, linewidth=.8)], CROP)


if __name__ == '__main__':
    app = QCoreApplication([])
    for name, p in build():
        p.save_project(os.path.join(common.SAMPLES, name + '.gra'))
    print(len(os.listdir(common.SAMPLES)), 'files')
