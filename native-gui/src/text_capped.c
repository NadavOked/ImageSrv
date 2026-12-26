/* #5599. Its own file on purpose: the drivers that read what a screen says link with -Wl,--wrap=text_make, and the
 * linker rewrites only a call that crosses object files. From inside text.c the call to text_make is not caught, and
 * the line drops out of their log. */
#include "text.h"

Text text_make_capped(cairo_t *cr, Font font, double px, int weight,
                      const char *utf8, int max_px, Dir dir) {
    int w, h;
    text_measure(cr, font, px, weight, utf8, dir, &w, &h);   /* not text_make: one layout in the text log, not two */
    return text_make(cr, font, px, weight, utf8, w <= max_px ? 0 : max_px, dir);
}
