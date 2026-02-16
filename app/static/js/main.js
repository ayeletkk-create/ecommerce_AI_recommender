// Main JS - Dark theme Plotly defaults & utilities

// ── Auto-inject dark theme into all Plotly charts ───────────────
(function() {
    var darkDefaults = {
        paper_bgcolor: 'rgba(0,0,0,0)',
        plot_bgcolor: 'rgba(0,0,0,0)',
        font: { color: '#94a3b8', family: 'Inter, sans-serif', size: 12 },
    };
    var darkAxis = {
        gridcolor: 'rgba(255,255,255,0.06)',
        zerolinecolor: 'rgba(255,255,255,0.06)',
        color: '#94a3b8',
    };

    var origNewPlot = Plotly.newPlot;
    Plotly.newPlot = function(id, data, layout, config) {
        layout = layout || {};
        // Merge dark defaults (don't override explicit values)
        if (!layout.paper_bgcolor) layout.paper_bgcolor = darkDefaults.paper_bgcolor;
        if (!layout.plot_bgcolor) layout.plot_bgcolor = darkDefaults.plot_bgcolor;
        layout.font = Object.assign({}, darkDefaults.font, layout.font || {});

        // Apply dark axis defaults
        ['xaxis', 'yaxis', 'yaxis2'].forEach(function(axis) {
            if (layout[axis]) {
                layout[axis] = Object.assign({}, darkAxis, layout[axis]);
            } else if (axis !== 'yaxis2') {
                layout[axis] = Object.assign({}, darkAxis);
            }
        });

        // Legend styling
        if (layout.legend) {
            layout.legend.font = layout.legend.font || { color: '#94a3b8' };
        }

        return origNewPlot.call(this, id, data, layout, config);
    };
})();
