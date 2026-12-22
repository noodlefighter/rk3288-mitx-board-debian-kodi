// SPDX-License-Identifier: MIT
/* Import a linear NV15 DMA-BUF as a byte texture and unpack it on Mali. */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <GLES2/gl2ext.h>
#include <X11/Xlib.h>
#include <X11/Xutil.h>

#include <stdio.h>
#include <stdlib.h>

#define DRM_ABGR8888 ('A' | ('B' << 8) | ('2' << 16) | ('4' << 24))

struct renderer {
    Display *x11;
    Window surface_window;
    int owns_window;
    int window_width, window_height;
    EGLDisplay display;
    EGLContext context;
    EGLSurface surface;
    PFNEGLCREATEIMAGEKHRPROC import_image;
    PFNEGLDESTROYIMAGEKHRPROC destroy_image;
    PFNGLEGLIMAGETARGETTEXTURE2DOESPROC bind_image;
    GLuint program;
    int program_mode;
    GLuint texture;
    GLint geometry;
    GLint scales;
    GLint matrix;
    GLint crop;
    GLint pq_peak;
    GLint field;
};

static const char vertex_shader[] =
    "attribute vec2 pos; varying vec2 uv;"
    "void main(){ gl_Position=vec4(pos,0.0,1.0);"
    "uv=pos*vec2(0.5,-0.5)+0.5; }";

static const char fragment_shader[] =
    "precision highp float; varying vec2 uv; uniform sampler2D bytes;"
    "uniform vec4 geometry; uniform vec4 scales; uniform vec2 matrix;"
    "uniform vec2 crop; uniform float pqPeak; uniform float field;"
    "float byteAt(float offset,float row){"
    " vec4 p=floor(texture2D(bytes,vec2((floor(offset/4.0)+0.5)/geometry.z,"
    " (row+0.5)/geometry.w))*255.0+0.5);"
    " float c=mod(offset,4.0);"
    " return c<1.0?p.r:(c<2.0?p.g:(c<3.0?p.b:p.a)); }"
    "float unpack10(float sampleIndex,float row){"
    " float bit=sampleIndex*10.0; float i=floor(bit/8.0);"
    " float shift=exp2(mod(bit,8.0));"
    " return mod(floor((byteAt(i,row)+256.0*byteAt(i+1.0,row))/shift),1024.0); }"
    "vec2 unpackChroma(float sampleIndex,float row){"
    " float bit=sampleIndex*10.0; float i=floor(bit/8.0);"
    " float shift=exp2(mod(bit,8.0));"
    " float word=byteAt(i,row)+256.0*byteAt(i+1.0,row)+65536.0*byteAt(i+2.0,row);"
    " float pair=floor(word/shift);"
    " return vec2(mod(pair,1024.0),mod(floor(pair/1024.0),1024.0)); }"
    "\n#ifdef HDR\n"
    "vec3 pqToLinear(vec3 rgb){"
    " vec3 p=pow(clamp(rgb,0.0,1.0),vec3(32.0/2523.0));"
    " return pow(max(p-3424.0/4096.0,0.0)/(2413.0/128.0-2392.0/128.0*p),"
    " vec3(16384.0/2610.0))*100.0; }"
    "vec3 hdrToSdr(vec3 rgb){"
    " vec3 linear=pqToLinear(rgb);"
    " float luma=dot(linear,vec3(0.2627,0.6780,0.0593));"
    " linear *= (1.0+luma/(pqPeak*pqPeak))/(1.0+luma);"
    " vec3 rec709=mat3(1.66049,-0.12455,-0.01815,"
    " -0.58764,1.13290,-0.10058,-0.07285,-0.00835,1.11873)*linear;"
    " rec709=clamp(rec709,0.0,1.0);"
    " return mix(12.92*rec709,1.055*pow(rec709,vec3(1.0/2.4))-0.055,"
    " step(vec3(0.0031308),rec709)); }"
    "\n#endif\n"
    "\n#ifdef YUYV\n"
    "vec4 yuyv(float x,float row){"
    " return texture2D(bytes,vec2((floor(x*0.5)+0.5)/geometry.z,(row+0.5)/geometry.w))*255.0; }"
    "\n#endif\n"
    "void main(){"
    " vec2 p=min(floor(uv*geometry.xy),geometry.xy-1.0)+crop;"
    "\n#ifdef YUYV\n"
    " vec4 pixel;"
    " if(field<0.0){ pixel=yuyv(p.x,p.y); }"
    " else {"
    "  float index=(p.y-field)*0.5;"
    "  float last=floor((geometry.y-1.0-field)*0.5);"
    "  float lo=2.0*clamp(floor(index),0.0,last)+field;"
    "  float hi=2.0*clamp(ceil(index),0.0,last)+field;"
    "  pixel=mix(yuyv(p.x,lo),yuyv(p.x,hi),fract(index));"
    " }"
    " float y=((mod(p.x,2.0)<1.0?pixel.r:pixel.b)-scales.x)*scales.y;"
    " vec2 c=(pixel.ga-128.0)*scales.z;"
    "\n#else\n"
    " float chroma=floor(p.x/2.0)*2.0;"
    " float row=scales.w+floor(p.y/2.0);"
    " float y=(unpack10(p.x,p.y)-scales.x)*scales.y;"
    " vec2 c=(unpackChroma(chroma,row)-512.0)*scales.z;"
    "\n#endif\n"
    " float r=y+2.0*(1.0-matrix.x)*c.y;"
    " float b=y+2.0*(1.0-matrix.y)*c.x;"
    " float g=(y-matrix.x*r-matrix.y*b)/(1.0-matrix.x-matrix.y);"
    " vec3 rgb=vec3(r,g,b);"
    "\n#ifdef HDR\n"
    " rgb=hdrToSdr(rgb);"
    "\n#endif\n"
    " gl_FragColor=vec4(clamp(rgb,0.0,1.0),1.0); }";

static GLuint compile_shader(GLenum type, const char *source, const char *defines)
{
    GLint ok;
    char message[512];
    GLuint shader = glCreateShader(type);
    const char *sources[] = {defines, source};
    glShaderSource(shader, 2, sources, NULL);
    glCompileShader(shader);
    glGetShaderiv(shader, GL_COMPILE_STATUS, &ok);
    if (ok)
        return shader;
    glGetShaderInfoLog(shader, sizeof(message), NULL, message);
    fprintf(stderr, "NV15 shader: %s\n", message);
    glDeleteShader(shader);
    return 0;
}

enum render_mode { NV15_SDR, NV15_HDR, YUYV_SDR };

static int use_program(struct renderer *r, enum render_mode mode)
{
    if (r->program && r->program_mode == (int)mode)
        return 1;

    const char *defines = mode == YUYV_SDR ? "#define YUYV\n" :
        (mode == NV15_HDR ? "#define HDR\n" : "");
    GLuint vs = compile_shader(GL_VERTEX_SHADER, vertex_shader, "");
    GLuint fs = compile_shader(GL_FRAGMENT_SHADER, fragment_shader, defines);
    GLuint program = 0;
    GLint linked = 0;
    if (vs && fs) {
        program = glCreateProgram();
        glAttachShader(program, vs);
        glAttachShader(program, fs);
        glBindAttribLocation(program, 0, "pos");
        glLinkProgram(program);
        glGetProgramiv(program, GL_LINK_STATUS, &linked);
    }
    glDeleteShader(vs);
    glDeleteShader(fs);
    if (!linked) {
        glDeleteProgram(program);
        return 0;
    }
    glDeleteProgram(r->program);
    r->program = program;
    r->program_mode = mode;
    glUseProgram(program);
    glUniform1i(glGetUniformLocation(program, "bytes"), 0);
    r->geometry = glGetUniformLocation(program, "geometry");
    r->scales = glGetUniformLocation(program, "scales");
    r->matrix = glGetUniformLocation(program, "matrix");
    r->crop = glGetUniformLocation(program, "crop");
    r->pq_peak = glGetUniformLocation(program, "pqPeak");
    r->field = glGetUniformLocation(program, "field");
    return 1;
}

void rk_nv15_close(struct renderer *r)
{
    if (!r)
        return;
    if (r->display != EGL_NO_DISPLAY) {
        eglMakeCurrent(r->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        if (r->surface != EGL_NO_SURFACE)
            eglDestroySurface(r->display, r->surface);
        if (r->context != EGL_NO_CONTEXT)
            eglDestroyContext(r->display, r->context);
        eglTerminate(r->display);
    }
    if (r->x11)
        XCloseDisplay(r->x11);
    free(r);
}

struct renderer *rk_nv15_open(unsigned long window)
{
    const EGLint context_attr[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE};
    const EGLint config_attr[] = {
        EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
        EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_NONE
    };
    XWindowAttributes attrs;
    EGLConfig configs[128], selected = NULL;
    EGLint count, visual;
    const char *stage = "X11 window";
    struct renderer *r = calloc(1, sizeof(*r));
    if (!r)
        return NULL;
    r->x11 = XOpenDisplay(NULL);
    if (!r->x11 || !XGetWindowAttributes(r->x11, window, &attrs))
        goto fail;
    stage = "EGL configuration";
    r->display = eglGetDisplay(r->x11);
    if (!eglInitialize(r->display, NULL, NULL) || !eglBindAPI(EGL_OPENGL_ES_API) ||
        !eglChooseConfig(r->display, config_attr, configs, 128, &count))
        goto fail;
    for (EGLint i = 0; i < count && i < 128; i++) {
        if (eglGetConfigAttrib(r->display, configs[i], EGL_NATIVE_VISUAL_ID, &visual) &&
            (VisualID)visual == XVisualIDFromVisual(attrs.visual)) {
            selected = configs[i];
            break;
        }
    }
    r->surface_window = window;
    r->window_width = attrs.width;
    r->window_height = attrs.height;
    if (!selected) {
        stage = "EGL child window";
        for (EGLint i = 0; i < count && i < 128; i++) {
            XVisualInfo pattern = {.screen = XScreenNumberOfScreen(attrs.screen)};
            int matches;
            if (!eglGetConfigAttrib(r->display, configs[i], EGL_NATIVE_VISUAL_ID, &visual) || !visual)
                continue;
            pattern.visualid = visual;
            XVisualInfo *info = XGetVisualInfo(r->x11, VisualIDMask | VisualScreenMask, &pattern, &matches);
            if (!info)
                continue;
            if (info->depth == 24) {
                XSetWindowAttributes child = {
                    .colormap = XCreateColormap(r->x11, RootWindowOfScreen(attrs.screen), info->visual, AllocNone),
                    .background_pixel = 0,
                    .border_pixel = 0,
                };
                r->surface_window = XCreateWindow(r->x11, window, 0, 0, attrs.width, attrs.height, 0,
                    info->depth, InputOutput, info->visual, CWColormap | CWBackPixel | CWBorderPixel, &child);
                selected = configs[i];
            }
            XFree(info);
            if (selected)
                break;
        }
        if (!selected)
            goto fail;
        r->owns_window = 1;
        XMapWindow(r->x11, r->surface_window);
        XSync(r->x11, False);
    }
    stage = "EGL context and window";
    r->context = eglCreateContext(r->display, selected, EGL_NO_CONTEXT, context_attr);
    r->surface = eglCreateWindowSurface(r->display, selected, r->surface_window, NULL);
    if (r->context == EGL_NO_CONTEXT || r->surface == EGL_NO_SURFACE ||
        !eglMakeCurrent(r->display, r->surface, r->surface, r->context))
        goto fail;
    eglSwapInterval(r->display, 0);
    r->import_image = (PFNEGLCREATEIMAGEKHRPROC)eglGetProcAddress("eglCreateImageKHR");
    r->destroy_image = (PFNEGLDESTROYIMAGEKHRPROC)eglGetProcAddress("eglDestroyImageKHR");
    r->bind_image = (PFNGLEGLIMAGETARGETTEXTURE2DOESPROC)eglGetProcAddress("glEGLImageTargetTexture2DOES");
    if (!r->import_image || !r->destroy_image || !r->bind_image)
        goto fail;
    stage = "shader";
    if (!use_program(r, NV15_SDR))
        goto fail;
    glGenTextures(1, &r->texture);
    glBindTexture(GL_TEXTURE_2D, r->texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    return r;

fail:
    fprintf(stderr, "Could not initialize NV15 renderer at %s [0x%x]\n", stage, eglGetError());
    rk_nv15_close(r);
    return NULL;
}

int rk_nv15_draw(struct renderer *r, int fd, int offset, int stride, int uv_row,
                 int width, int height, int crop_x, int crop_y,
                 int window_width, int window_height,
                 int full_range, int field, float kr, float kb, float pixel_aspect, float pq_peak)
{
    static const GLfloat positions[] = {-1,-1, 1,-1, -1,1, 1,1};
    const int yuyv = uv_row < 0;
    if (!use_program(r, yuyv ? YUYV_SDR : (pq_peak > 0.0f ? NV15_HDR : NV15_SDR)))
        return 0;
    int packed_width = stride / 4;
    int packed_height = yuyv ? height : uv_row + (crop_y + height + 1) / 2;
    const EGLint attributes[] = {
        EGL_WIDTH, packed_width, EGL_HEIGHT, packed_height,
        EGL_LINUX_DRM_FOURCC_EXT, DRM_ABGR8888,
        EGL_DMA_BUF_PLANE0_FD_EXT, fd,
        EGL_DMA_BUF_PLANE0_OFFSET_EXT, offset,
        EGL_DMA_BUF_PLANE0_PITCH_EXT, stride, EGL_NONE
    };
    EGLImageKHR image = r->import_image(r->display, EGL_NO_CONTEXT, EGL_LINUX_DMA_BUF_EXT, NULL, attributes);
    if (image == EGL_NO_IMAGE_KHR) {
        fprintf(stderr, "Could not import packed NV15 bytes [0x%x]\n", eglGetError());
        return 0;
    }
    r->bind_image(GL_TEXTURE_2D, image);
    if (r->owns_window && (r->window_width != window_width || r->window_height != window_height)) {
        r->window_width = window_width;
        r->window_height = window_height;
        XResizeWindow(r->x11, r->surface_window, window_width, window_height);
        XSync(r->x11, False);
    }
    glViewport(0, 0, window_width, window_height);
    glClearColor(0, 0, 0, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    float aspect = (float)width * pixel_aspect / height;
    int draw_width = window_width, draw_height = window_height;
    if ((float)window_width / window_height > aspect)
        draw_width = (int)(window_height * aspect);
    else
        draw_height = (int)(window_width / aspect);
    glViewport((window_width - draw_width) / 2, (window_height - draw_height) / 2, draw_width, draw_height);
    glUniform4f(r->geometry, width, height, packed_width, packed_height);
    if (yuyv)
        glUniform4f(r->scales, full_range ? 0 : 16, 1.0f / (full_range ? 255 : 219),
                   1.0f / (full_range ? 255 : 224), 0);
    else
        glUniform4f(r->scales, full_range ? 0 : 64, 1.0f / (full_range ? 1023 : 876),
                   1.0f / (full_range ? 1023 : 896), uv_row);
    glUniform2f(r->matrix, kr, kb);
    glUniform2f(r->crop, crop_x, crop_y);
    glUniform1f(r->pq_peak, pq_peak);
    glUniform1f(r->field, field);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, positions);
    glEnableVertexAttribArray(0);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
    /* The decoder may reuse the source as soon as this call returns. */
    glFinish();
    r->destroy_image(r->display, image);
    GLenum error = glGetError();
    if (error != GL_NO_ERROR) {
        fprintf(stderr, "NV15 rendering failed [0x%x]\n", error);
        return 0;
    }
    return eglSwapBuffers(r->display, r->surface);
}
