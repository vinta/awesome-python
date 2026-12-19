Use Plotly to export the same chart as a PDF and an interactive HTML file that works offline. Pick Vega-Altair if your server can't run a browser.

How to choose:

- Hover and zoom in a single offline HTML file: Plotly
- HTML and PDF from a server without a browser: Vega-Altair
- One PDF page per region: Matplotlib
- One plot per region on the same page: seaborn
- Zooming in on the same dates across charts: Bokeh

### Plotly

Pick Plotly if you want readers to hover over a point to see that month's sales. [`fig.write_html("sales.html")`](https://plotly.com/python/interactive-html-export/) puts the chart and Plotly.js in one file. [`fig.write_image("sales.pdf")`](https://plotly.com/python/static-image-export/) needs Kaleido and Chrome or Chromium.

### Vega-Altair

Use Vega-Altair with [vl-convert](https://github.com/vega/vl-convert) to generate both files without a browser. Build the chart from a [sales DataFrame](https://altair-viz.github.io/user_guide/saving_charts.html#standalone-dashboard-as-an-html-file) so the HTML includes the data. Use [`chart.save("sales.html", inline=True)`](https://altair-viz.github.io/user_guide/saving_charts.html#offline-html-support) to include the JavaScript too, and [`chart.save("sales.pdf")`](https://altair-viz.github.io/user_guide/saving_charts.html#png-svg-and-pdf-format) for print.

### Matplotlib

Pick Matplotlib for a sales report with one page per region. Open `sales.pdf` with [`PdfPages`](https://matplotlib.org/stable/api/backend_pdf_api.html#matplotlib.backends.backend_pdf.PdfPages) and call `pdf.savefig(fig)` once per chart.

### seaborn

Use seaborn to compare monthly sales side by side. Pass `col="region"` to [`relplot()`](https://seaborn.pydata.org/generated/seaborn.relplot.html) for a separate plot per region. Call [`savefig("sales.pdf")`](https://seaborn.pydata.org/generated/seaborn.FacetGrid.savefig.html) on the grid it returns.

### Bokeh

Use Bokeh to zoom in on the same months across all regions. Give the plots [the same `x_range`](https://docs.bokeh.org/en/latest/docs/user_guide/interaction/linking.html#linked-panning). For [offline use](https://docs.bokeh.org/en/latest/docs/reference/resources.html#bokeh.resources.Resources), call [`save(layout, "sales.html", resources="inline")`](https://docs.bokeh.org/en/latest/docs/reference/io.html#bokeh.io.save). For print, [export SVG with a headless browser](https://docs.bokeh.org/en/latest/docs/user_guide/output/export.html#exporting-svg-images) and convert it to PDF.
