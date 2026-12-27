# Review images offline

[Run the local app from this checkout](development.md#run-the-app-from-a-checkout) and open **Images**. Use a new project or back up an existing one before opening it. This checkout upgrades the database.

The [boat example](../examples/quickstart/images/) uses fictional illustrations and detector output. You can try either task first. The app reads the files you select. It never follows image links in traces or annotations, runs a detector or sends the files to a model.

## Count objects in a generated image

1. Choose **Generated images**. Enter source `Studio`, run ID `boats` and prompt group `sailboats`. Keep **Development**.
2. Enter the prompt "Draw exactly two boats with red sails." Select `cove.webp` and `lake.webp` and choose **Import and review**.
3. Fail the cove image and write "Only one boat." Pass the lake image. Defer when the prompt is ambiguous or you cannot tell how many objects are visible.
4. Open **All batches** and choose the saved run. You can inspect the original files, revise a label with a reason or undo the last label.

Use one prompt per batch and reuse the prompt group for related prompts, variants and reruns. Keep them in the same split. The app checks group IDs, repeated prompt text and identical files. It cannot recognize every paraphrase or edited image. A failed download leaves no image to judge. Keep it out of the count.

## Check for missed objects

1. In **Images**, choose **Import images** if you already have a batch. Choose **Object detection**. Use source `Marina` and run ID `harbor-01`.
2. Select [references.json](../examples/quickstart/images/references.json), [predictions.json](../examples/quickstart/images/predictions.json) and [completion.json](../examples/quickstart/images/completion.json) in the corresponding fields. Select all three WebP files in that folder. Keep **Development**, class `boat` and minimum confidence `0.5`.
3. Choose **Import and review**. Solid blue boxes mark the references. Dashed orange boxes show predictions. Hover or use **Inspect a box** to read its class, coordinates and confidence. Look for each clear reference in the predictions at or above the cutoff. Ignore extra predictions. Defer uncertain cases.
4. Check your labels before choosing **Lock labels and reveal**. This saves the comparison and permanently locks those labels. On development images, inspect a matched box to see its partner and overlap.

| Image | Evidence | Expected decision |
| --- | --- | --- |
| Cove | One boat with a matching prediction and a second box over water | Pass. The extra prediction is counted separately. |
| Lake | Two boats. The detector finished with no predictions. | Fail. Both boats are missing, but the image counts once. |
| Harbor | The detector skipped the image. | Exclude. There is no completed result to judge. |

With these decisions, the check reports **1 of 2 images** with a missed object and one extra prediction. The other two rows count your failures that the check passed and your passes that the check failed. A row with no eligible cases says **No cases**.

### Try the frozen rule

Import a second detection batch with source `Marina`, run ID `harbor-02` and the four files in [test](../examples/quickstart/images/test/). Under **Check**, select **Test · Marina · harbor-01**. The box in `inlet.webp` has confidence exactly at the cutoff. Label it and lock the result. A pass gives **0 of 1** images with a miss. Test reports show totals only.

A development batch needs at least one eligible Pass or Fail before you can reuse its rule. The class map, selected class, confidence cutoff, overlap threshold and rule version stay fixed. Use fresh image files and new image IDs within each source. These examples test the workflow. To assess a real detector, collect independent labels on unseen images before relying on the check.

## Bring your own files

Use a unique source and run ID pair for each batch. Importing the same evidence again reopens the saved batch. The project keeps the original bytes, including embedded metadata, plus the prompt or boxes, completion status, settings and label history. Choose only files you have permission to store.

- Select up to 100 still PNG, JPEG or WebP images, each at most 32 megapixels. The entire upload must fit within 125 MiB. Each JSON file can be up to 8 MiB.
- In the COCO references, use unique numeric IDs for images, categories and annotations. Match plain file names exactly. Give boxes in pixels as `[left, top, width, height]` in the displayed orientation. Check that the dimensions agree with the original.
- Supply predictions as a JSON list. Each prediction needs an image ID, category ID, box and confidence score from 0 to 1. Prediction IDs are optional. Use `[]` for a run with no predictions. A missing file is an import error.
- Use one completion record per image with `image_id`, `run_id` and `status`. Only `completed` confirms a result. A missing record, `unknown`, `skipped`, `failed` or a missing original counts as missing evidence. The app rejects duplicate records and predictions for skipped images.
- Limit each image to 100 references and 300 predictions, with at most 10,000 of each per batch. Out-of-bounds or empty boxes stop the import. The app excludes crowd or disputed references, unclear class mappings and missing confidence for the selected class. It reports images with no reference of that class separately.

The `missed-object/v1` check pairs boxes of the selected class one to one. Intersection over union (IoU) is the area shared by the two boxes divided by the area covered by either. A pair needs IoU of at least 0.5. The check finds the most pairs, then the greatest total IoU, breaking ties in a stable ID order. Any remaining reference makes the image a failure. Only eligible images with a Pass or Fail enter the rate. The rate describes this batch alone.

## Keyboard controls

Use **Z** to switch between fit and actual size. Drag to pan, or focus the viewer and use the arrow keys. Scroll over the image to zoom. **O** cycles both box layers, references, predictions and neither.

Use **J** and **K** for next and previous, **P** to pass, **F** to write a failure note, **D** to defer and **U** to undo the last label before locking. Save a failure with Ctrl+Enter or Command+Enter.
