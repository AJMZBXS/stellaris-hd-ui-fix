VertexStruct VS_DEFAULT_TEXT_INPUT
{
	float4	vPosition	: POSITION;
	float2	vTexCoord	: TEXCOORD0;
	float4	vColor		: COLOR;
};

VertexStruct VS_DEFAULT_TEXT_OUTPUT
{
	float4	vPosition	: PDX_POSITION;
	float2	vTexCoord	: TEXCOORD0;
	float4	vColor		: TEXCOORD1;
	float4	vHdGrid		: TEXCOORD2;		// HD UI Text: position on the screen (-1..1), screen halves per layout unit
};


ConstantBuffer( TextVertex, 1, 1 )		# Default vertex constants
{
	float4x4	_TextMatrix_;
	float4		_TextModColor_;
};

ConstantBuffer( TextPixel, 0, 0 )		# Default pixel constants
{
	float4		_TextColorAdd_;
};


Code
	ConstantBuffers = { TextVertex }
[[
	VS_DEFAULT_TEXT_OUTPUT DefaultTextVertexShader( VS_DEFAULT_TEXT_INPUT v )
	{
		VS_DEFAULT_TEXT_OUTPUT Out;

		Out.vPosition  	= mul( _TextMatrix_, v.vPosition );
		Out.vTexCoord  	= v.vTexCoord;
		Out.vColor		= v.vColor * _TextModColor_;
		Out.vHdGrid		= float4( Out.vPosition.xy, _TextMatrix_[0][0], _TextMatrix_[1][1] );

		return Out;
	}
]]


Code
	ConstantBuffers = { TextPixel }
[[
#ifdef PDX_DIRECTX_11
	// HD UI Text: a page made by tools/hdfont.py is not a picture but a memory of 32-bit words, described in that file.
	// For every glyph it holds finished pictures for the scales 1.0, 1.1 ... 2.0, one pixel for one pixel of the screen,
	// and one of three times the size, which is averaged for any other scale. The texture coordinates only carry the number
	// of the glyph and the place inside its rectangle.
	// The GUI's virtual size is a whole number, so 1.8 on a 2160 line screen is really 2160 / 1199 = 1.8015.
	// vReal = that true scale in pixels per unit (0 = unknown), vPos = centre of this pixel on the screen.
	static const int HD_FONT_MAGIC = 72 + 68 * 256 + 84 * 65536;		// "HDT", followed by "2"
	static const int HD_FONT_FIRST = 8;
	static const int HD_FONT_ENTRY = 25;
	static const int HD_FONT_BASE = 11;									// number of the picture of three times the size

	// a page is 4096 words wide; in the smaller textures of other fonts most of these places do not exist and read as 0
	int4 HdFontWord( in sampler2D _Font_, int n )
	{
		return int4( _Font_._Texture.Load( int3( n & 4095, n >> 12, 0 ) ).bgra * 255.0 + 0.5 );
	}

	// One pixel of a picture. Kind 0: coverage; 1: coverage of the glyph and the dark glow around it; 2: finished colour, premultiplied
	float4 HdFontPixel( in sampler2D _Font_, int nKind, int nFirst, int2 vSize, int2 p )
	{
		float4 c = float4( 0, 0, 0, 0 );
		if ( p.x >= 0 && p.y >= 0 && p.x < vSize.x && p.y < vSize.y )
		{
			int i = p.y * vSize.x + p.x;
			int n = i & 7;
			int4 w = HdFontWord( _Font_, nFirst + ( nKind == 0 ? i >> 3 : nKind == 1 ? i >> 1 : i ) );
			if ( nKind == 0 )
			{
				int b = n < 4 ? ( n < 2 ? w.x : w.y ) : ( n < 6 ? w.z : w.w );
				c.x = float( ( n & 1 ) == 0 ? b & 15 : b >> 4 ) / 15.0;
			}
			else if ( nKind == 1 )
				c.xy = float2( ( n & 1 ) == 0 ? w.xy : w.zw ) / 255.0;
			else
				c = float4( float3( w.zyx ) * ( float( w.w ) / 65025.0 ), float( w.w ) / 255.0 );
		}
		return c;
	}

	float4 HdFontColour( float4 c, int nKind, float vLight )
	{
		if ( nKind == 0 )
			return float4( 1, 1, 1, c.x );
		if ( nKind == 2 )
			return float4( c.rgb / max( c.a, 0.0001 ), c.a );
		float vAlpha = 1.0 - ( 1.0 - c.x ) * ( 1.0 - c.y );
		return float4( ( vLight * c.x / max( vAlpha, 0.0001 ) ).xxx, vAlpha );
	}

	bool HdFontSample( in sampler2D _Font_, float2 vUV, float2 vPos, float2 vReal, out float4 vResult )
	{
		vResult = float4( 0, 0, 0, 0 );
		float2 vDx = ddx( vUV );
		float2 vDy = ddy( vUV );
		int4 vMagic = HdFontWord( _Font_, 0 );
		if ( vMagic.x + vMagic.y * 256 + vMagic.z * 65536 != HD_FONT_MAGIC || vMagic.w != 50 )
			return false;

		int4 vHead = HdFontWord( _Font_, 1 );		// kind, brightness of the glyphs, units per cell
		int4 vGrid = HdFontWord( _Font_, 2 );		// columns, rows
		int nKind = vHead.x;
		float vLight = float( vHead.y ) / 255.0;
		float vPitch = float( vHead.z );
		float2 vPage = float2( vGrid.xy ) * vPitch;			// size of the page in layout units
		int2 vCell = int2( floor( vUV * float2( vGrid.xy ) + 0.004 ) );		// a pixel exactly on the left edge must not slip into the cell before
		int nEntry = HD_FONT_FIRST + HD_FONT_ENTRY * ( vCell.y * vGrid.x + vCell.x );
		int4 vRect = HdFontWord( _Font_, nEntry );
		float2 vPen = vUV * vPage - float2( vCell ) * vPitch + float2( vRect.x - 128, 128 - vRect.y );		// units from the pen, down from the baseline

		vDx *= vPage;										// units per pixel
		vDy *= vPage;
		float2 vRate = max( float2( length( vDx ), length( vDy ) ), 0.00001 );
		float vStep = round( ( vReal.x + vReal.y ) * 5.0 ) * 0.1;
		float2 vOff = abs( vReal - vStep ) / 0.0025 + abs( vReal * vRate - 1.0 ) * ( vStep / 0.01 );
		int nStep = int( vStep * 10.0 + 0.5 );
		bool bExact = abs( vDx.y ) + abs( vDy.x ) < 0.002 * vRate.x && max( vOff.x, vOff.y ) < vStep && ( nStep == 30 || ( nStep >= 10 && nStep <= 20 ) );
		int nPicture = bExact && nStep < 30 ? nStep - 10 : HD_FONT_BASE;
		int4 vA = HdFontWord( _Font_, nEntry + 1 + 2 * nPicture );
		int4 vB = HdFontWord( _Font_, nEntry + 2 + 2 * nPicture );
		if ( bExact && vB.w == 0 )							// rare glyphs have the large picture only
		{
			bExact = false;
			vA = HdFontWord( _Font_, nEntry + 1 + 2 * HD_FONT_BASE );
			vB = HdFontWord( _Font_, nEntry + 2 + 2 * HD_FONT_BASE );
		}
		int nFirst = vA.x + vA.y * 256 + vA.z * 65536;
		int2 vSize = int2( vA.w, vB.x );
		int2 vFrom = int2( vB.y - 128, 128 - vB.z );		// first column and row, counted from the pen and the baseline

		if ( bExact )
		{
			// The place of pen and baseline on the screen is rounded once, then pixels are counted from there: no row or column of
			// a glyph can appear twice or get lost, and all glyphs of a line stand on the same row.
			float2 vPlace = round( ( vPos / vReal - vPen ) * 64.0 ) / 64.0;		// layout units on the screen
			int2 p = int2( floor( vPos - vPlace * vReal - 0.02 ) );
			vResult = HdFontColour( HdFontPixel( _Font_, nKind, nFirst, vSize, p - vFrom ), nKind, vLight );
			return true;
		}

		// Any other scale: average the large picture over the pixel's footprint. The horizontal weights soften stems and
		// the alpha curve lifts edges exactly as tools/hdfont.py does for the finished pictures (native text look).
		// Text smaller than 1x (names on the galaxy map from far away) would get too bold that way: plain average there.
		static const float vWeight[3] = { 0.3188, 0.1531, 0.0281 };
		float vSmall = saturate( max( vRate.x, vRate.y ) * 2.5 - 2.5 );		// 0 from 1x up, 1 from 0.7x down
		float2 vTexel = vPen * 3.0 - float2( vFrom ) - 0.5;
		float4 vSum = float4( 0, 0, 0, 0 );
		[loop] for ( int i = 0; i < 6; ++i )
		{
			[loop] for ( int j = 0; j < 4; ++j )
			{
				float2 q = vTexel + vDx * ( ( i * 1.2 - 3.0 ) * ( 1.0 - 0.34 * vSmall ) ) + vDy * ( j * 0.75 - 1.125 );
				int2 n = int2( floor( q ) );
				float2 f = q - float2( n );
				float4 vTap = HdFontPixel( _Font_, nKind, nFirst, vSize, n ) * ( ( 1.0 - f.x ) * ( 1.0 - f.y ) )
					+ HdFontPixel( _Font_, nKind, nFirst, vSize, n + int2( 1, 0 ) ) * ( f.x * ( 1.0 - f.y ) )
					+ HdFontPixel( _Font_, nKind, nFirst, vSize, n + int2( 0, 1 ) ) * ( ( 1.0 - f.x ) * f.y )
					+ HdFontPixel( _Font_, nKind, nFirst, vSize, n + int2( 1, 1 ) ) * ( f.x * f.y );
				vSum += vTap * ( vWeight[ i < 3 ? 2 - i : i - 3 ] * 0.25 );
			}
		}
		if ( nKind < 2 )
			vSum.x += vSum.x * ( 1.0 - vSum.x ) * ( 1.1410 - 0.7442 * vSum.x ) * ( 1.0 - vSmall );
		vResult = HdFontColour( vSum, nKind, vLight );
		return true;
	}
#endif

	//@ hd_sprite.fxh	(tools/hdshader.py puts the core of that file here)

	float4 HdFontTextureSample( in sampler2D _FontTexture_, float2 vTexCoord, float2 vPos, float2 vReal )
	{
	    float4 OutColor = tex2D( _FontTexture_, vTexCoord );
	#ifdef PDX_DIRECTX_11
		// Whatever has no page of ours is treated like the sprites: the small pictures inside a text, such as those of the resources,
		// which are drawn by this shader as well, and the glyphs of all other fonts.
		float4 vHd;
		float4 vBig;
		bool bHd = HdFontSample( _FontTexture_, vTexCoord, vPos, vReal, vHd );
		bool bBig = HdHidden( _FontTexture_, vTexCoord, float2( 0, 0 ), bHd, vBig );
		float4 vOther = HdSpriteUnless( _FontTexture_, vTexCoord, float2( 0, 0 ), bHd || bBig );
		OutColor = bHd ? vHd : bBig ? vBig : vOther;
	#endif
		OutColor.rgb += _TextColorAdd_.rgb;
		return OutColor;
	}

	float4 DefaultFontTextureSample( in sampler2D _FontTexture_, float2	vTexCoord )
	{
		return HdFontTextureSample( _FontTexture_, vTexCoord, float2( 0, 0 ), float2( 0, 0 ) );
	}

	float4 DefaultTextPixelShader( VS_DEFAULT_TEXT_OUTPUT v, in sampler2D _FontTexture_ )
	{
		float2 vPos = float2( 0, 0 );
		float2 vReal = float2( 0, 0 );
	#ifdef PDX_DIRECTX_11
		// size of the screen (or render target) in pixels, exact: this pixel's number against its place in -1..1
		vPos = v.vPosition.xy;
		vReal = abs( v.vHdGrid.zw ) * round( vPos * 2.0 / float2( 1.0 + v.vHdGrid.x, 1.0 - v.vHdGrid.y ) ) * 0.5;
	#endif
	    float4 OutColor = HdFontTextureSample( _FontTexture_, v.vTexCoord, vPos, vReal );
		OutColor *= v.vColor;
	    return OutColor;
	}
]]
