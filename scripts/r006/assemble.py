"""Offline production-assembler reconstruction for R006 recovered pages."""
import json
from pathlib import Path

from scripts.r006.core import canonical, sha


def load_real():
    from paddlex.inference.pipelines.paddleocr_vl import pipeline as P, result as R
    return P, R


def header_for(px, page_path, width, height):
    ms = px.get_model_settings(None, None, None, None, None, None, None, None)
    ms['return_layout_polygon_points'] = True
    return {'header': {'input_path': str(page_path), 'page_index': None, 'page_count': None,
                       'width': width, 'height': height}, 'model_settings': ms}


def assemble_from_settings(settings, transform, layout, header, contents, drop_figures=()):
    """Run the real PaddleX assembler on the recorded block metadata and raw texts."""
    import numpy as np
    P, R = load_real()
    blocks = []
    for meta in transform['post_merge_blocks']:
        shape = meta.get('crop_shape')
        blocks.append({'img': np.zeros(shape, dtype=np.uint8) if shape else None,
                       'box': meta['box'], 'label': meta['label'],
                       'group_id': meta.get('group_id'), 'quad': meta.get('quad'),
                       'polygon_points': meta.get('polygon_points')})
    batch, id2pixel = {}, {}
    for e in settings['entries']:
        key = tuple(e['pixel_key'])
        info = batch.setdefault(key, {'images': [], 'queries': [], 'figure_token_maps': [],
                                      'vlm_block_ids': [], 'curr_vlm_block_idx': 0,
                                      'vlm_results': []})
        info['queries'].append(e['prompt'])
        info['figure_token_maps'].append(e.get('figure_token_map') or {})
        info['vlm_block_ids'].append((0, e['j']))
        id2pixel[(0, e['j'])] = key
        info['images'].append(None)
        info['vlm_results'].append({'result': contents.get(f"r{e['j']}", '')})
    cfg = settings['layout_prep_cfg']
    vis = ['image', 'header_image', 'footer_image', 'seal'] + (
        [] if cfg['use_chart_recognition'] else ['chart'])
    parsing, _, _ = P._PaddleOCRVLPipeline._paddleocr_vl_assemble_parsing_results(
        None, [blocks], batch, id2pixel, set(drop_figures or settings.get('drop_figures', [])), vis)
    res = dict(header['header'], doc_preprocessor_res={}, layout_det_res=layout,
               table_res_list=[], parsing_res_list=parsing[0], spotting_res={},
               imgs_in_doc=[], model_settings=header['model_settings'])
    result = R.PaddleOCRVLResult(res)
    md = result.markdown['markdown_texts'].encode('utf8')
    js = (json.dumps(result.json, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf8')
    return md, js, parsing[0]


def assemble_from_parsed_blocks(parsed_blocks, layout, header, allow_labels=()):
    """Re-export already parsed blocks through PaddleOCRVLResult (header case, 0 calls)."""
    P, R = load_real()
    blocks = []
    for b in parsed_blocks:
        blk = R.PaddleOCRVLBlock(label=b['label'], bbox=b['bbox'], content=b['content'],
                                 group_id=b.get('group_id'), polygon_points=b.get('polygon_points'),
                                 quad=b.get('quad'))
        if b.get('image_path'):
            blk.image = {'path': b['image_path'], 'img': None}
        blocks.append(blk)
    ms = dict(header['model_settings'])
    if allow_labels:
        present = set(allow_labels)
        ms['markdown_ignore_labels'] = [x for x in (ms.get('markdown_ignore_labels') or [])
                                        if x not in present]
    res = dict(header['header'], doc_preprocessor_res={}, layout_det_res=layout, table_res_list=[],
               parsing_res_list=blocks, spotting_res={}, imgs_in_doc=[], model_settings=ms)
    result = R.PaddleOCRVLResult(res)
    md = result.markdown['markdown_texts'].encode('utf8')
    js = (json.dumps(result.json, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf8')
    return md, js


def header_excluded_labels(header):
    return list(header['model_settings'].get('markdown_ignore_labels') or [])
