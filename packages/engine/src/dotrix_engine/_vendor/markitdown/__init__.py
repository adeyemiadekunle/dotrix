"""The parts of Microsoft's markitdown 0.1.8 (MIT, https://github.com/microsoft/markitdown) that dotrix uses: its
PDF, Word, PowerPoint, HTML and CSV converters and what they need, unchanged.

Not copied: `MarkItDown` itself, which loads magika (a file-type model on onnxruntime, sympy and numpy, about 130 MB)
to guess formats; dotrix always knows the extension and picks the converter itself (dotrix_engine/ingest.py). Nor the
Excel converters, which need pandas; ingest.py reads .xlsx with openpyxl. See LICENSE.
"""
from ._base_converter import DocumentConverter, DocumentConverterResult
from ._exceptions import FileConversionException, MissingDependencyException
from ._stream_info import StreamInfo

__all__ = ["DocumentConverter", "DocumentConverterResult", "FileConversionException", "MissingDependencyException",
           "StreamInfo"]
