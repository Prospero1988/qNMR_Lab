from copy import deepcopy
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
import csv
import numpy as np
import pytest
from PIL import Image
from matplotlib.figure import Figure
from PySide6 import QtWidgets as W
from qnmr.gui import MainWindow
from qnmr.reports import spectrum_png
from qnmr.storage import project_dict
from qnmr.quantification import calculate_project,is_current


@pytest.mark.parametrize('limits',[
    [[4.62,4.77],[-10,123.4]],
    [[4.77,4.62],[123.4,-10]],
    [[4.15,4.25],[50,150]],
    [[4.15,4.25],[-150,-50]],
])
def test_png_uses_exact_axes_and_clips_outside_rois(project,tmp_path,limits):
    m=project.samples[0].measurements[0];before=deepcopy(project_dict(project))
    arrays={key:a.copy() for key,a in m.arrays.items()};captured=[];original=Figure.savefig
    def save(fig,*args,**kwargs):
        captured.append(fig);return original(fig,*args,**kwargs)
    target=tmp_path/'view.png'
    with patch.object(Figure,'savefig',save):data=spectrum_png(m,target,view_range=limits)
    assert data==target.read_bytes() and Image.open(BytesIO(data)).size==(1800,684)
    ax=captured[0].axes[0];x,y=np.sort(limits,axis=1)
    assert ax.get_xlim()==(x[1],x[0]) and ax.get_ylim()==tuple(y)
    expected=[r for r in m.rois if r.high>=x[0] and r.low<=x[1]]
    assert len(ax.texts)==len(ax.patches)==len(expected)==1
    assert all(t.get_clip_on() for t in ax.texts)
    assert project_dict(project)==before
    for key,a in arrays.items():np.testing.assert_array_equal(m.arrays[key],a)


def test_gui_export_snapshots_the_active_tab_view_without_changing_results(app,project,tmp_path):
    assert not calculate_project(project)
    sample=project.samples[0];m=sample.measurements[0]
    other=deepcopy(m);other.id='other-acquisition';sample.measurements.append(other)
    window=MainWindow(project);window.open_measurement(sample,other);window.open_measurement(sample,m)
    window.show();app.processEvents();workspace=window.current_workspace()
    workspace.view.setRange(xRange=(4.62,4.77),yRange=(-10,123.4),padding=0)
    app.processEvents();limits=deepcopy(workspace.view.viewRange())
    before=deepcopy(project_dict(project));captured=[];original=Figure.savefig
    def save(fig,*args,**kwargs):captured.append(fig);return original(fig,*args,**kwargs)
    def choose(*args,**kwargs):
        # A modal save dialog must not change the snapshot selected for export.
        workspace.view.setRange(xRange=(4,5),yRange=(-500,500),padding=0)
        return str(tmp_path/'selected.png'),'PNG (*.png)'
    with patch.object(W.QFileDialog,'getSaveFileName',side_effect=choose),patch.object(Figure,'savefig',save):
        workspace.export_spectrum()
    assert (tmp_path/'selected.png').is_file()
    assert captured[0].axes[0].get_xlim()==tuple(reversed(limits[0]))
    assert captured[0].axes[0].get_ylim()==tuple(limits[1])
    assert project_dict(project)==before and is_current(project,sample,m) and not window.dirty
    window.close()


def test_full_spectrum_fallback_remains_available_for_bundle_exports(project):
    m=project.samples[0].measurements[0];captured=[]
    with patch.object(Figure,'savefig',side_effect=lambda *a,**k:None,autospec=True) as save:
        spectrum_png(m);fig=save.call_args.args[0]
    ax=fig.axes[0];x=m.arrays['ppm']
    assert ax.get_xlim()[0]>=x.max() and ax.get_xlim()[1]<=x.min()
    assert len(ax.texts)==len(m.rois)


def test_csv_keeps_all_processed_points_when_view_is_zoomed(app,project,tmp_path):
    window=MainWindow(project);sample=project.samples[0];m=sample.measurements[0]
    window.open_measurement(sample,m);workspace=window.current_workspace()
    workspace.view.setRange(xRange=(4.62,4.77),yRange=(-10,123),padding=0)
    with patch.object(W.QFileDialog,'getSaveFileName',return_value=(str(tmp_path/'all.csv'),'Spectrum values (*.csv)')):
        workspace.export_spectrum()
    with (tmp_path/'all.csv').open(encoding='utf-8-sig',newline='') as stream:rows=list(csv.reader(stream))
    np.testing.assert_array_equal([float(row[0]) for row in rows[1:]],m.arrays['ppm'])
    window.close()


@pytest.mark.parametrize('limits',[
    [[1,1],[0,2]], [[1,2],[0,0]], [[1,float('nan')],[0,2]],
    [[1,2],[0,float('inf')]], [1,2],
])
def test_invalid_view_is_rejected_before_writing(project,tmp_path,limits):
    target=tmp_path/'invalid.png'
    with pytest.raises(ValueError):spectrum_png(project.samples[0].measurements[0],target,view_range=limits)
    assert not target.exists()
